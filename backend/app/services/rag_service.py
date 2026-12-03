"""RAG 核心链路：检索上下文 -> 构造 Prompt -> 调用 LLM。

提供非流式（:func:`answer_question`）与流式（:func:`answer_question_stream`）两种入口，
均返回带引用溯源（sources）的结果。
"""
from __future__ import annotations

import logging
import math
import re
import unicodedata
from typing import AsyncGenerator, Dict, List

from app.core import llm
from app.core.config import settings
from app.core.embeddings import OllamaError
from app.db.session import session_scope
from app.services import rag_retrieval
from app.services import store as db
from app.services.badge_service import evaluate_badges
from app.services.rag_grounding import LOW_GROUNDING_NOTICE, is_grounded, text_features

logger = logging.getLogger("yzt")

# 高质量 System Prompt：要求整合成连贯叙述（而非罗列摘录），同时严格禁止编造
SYSTEM_PROMPT = (
    "你是“元·智体”教学助手，专门为学生进行课程答疑。你的回答要像一位耐心的助教在讲解，"
    "而不是把资料原文抄给学生。请严格遵守以下规则：\n"
    "1. 事实边界：回答中的每一个事实、定义、数字、结论、代码都必须能在下方【参考资料】中"
    "找到依据。禁止补充资料之外的例子、结论、扩展知识或你自己的先验知识。\n"
    "2. 表达自由：在不改变原意的前提下，你可以且应该改写措辞、合并重复内容、调整顺序，"
    "把多个片段整合成一段连贯、通顺、好懂的讲解。不要逐条摘抄或原文复述。\n"
    "3. 资料不足时：如实说明“课程资料中没有涉及……”，可以顺带指出资料里确实讲到的相邻内容，"
    "但绝不允许为了凑出答案而自行推测或补全。\n"
    "4. 完全无关时：直接回复“抱歉，根据现有课程资料我无法回答这个问题。”\n"
    "5. 引用标注：在相应内容后用 [来源N] 标注依据，N 对应参考资料编号。\n"
    "6. 排版：输出纯文本，禁止使用 Markdown 语法（不要 **加粗**、# 标题、表格、``` 代码块）。"
    "需要分点时用“1. ”“2. ”这样的数字编号另起一行。\n"
    "7. 使用与学生提问一致的语言（默认中文）作答，篇幅控制在 300 字以内。"
)


def _build_context(chunks: List[Dict]) -> str:
    """把检索到的片段拼成带编号、带出处的上下文。"""
    parts: List[str] = []
    for i, chunk in enumerate(chunks, start=1):
        page = chunk.get("page") or 0
        loc = f"，第 {page} 页" if page else ""
        parts.append(f"[来源{i}] 《{chunk['doc']}》{loc}\n{chunk['text']}")
    return "\n\n".join(parts)


def _build_sources(chunks: List[Dict]) -> List[Dict]:
    """按 (文档, 页码) 去重，生成引用溯源列表。"""
    seen = set()
    sources: List[Dict] = []
    for chunk in chunks:
        page = chunk.get("page") or 0
        key = (chunk["doc"], page)
        if key in seen:
            continue
        seen.add(key)
        sources.append({"doc": chunk["doc"], "page": page or None})
    return sources


def _build_messages(question: str, context: str) -> List[Dict[str, str]]:
    user_content = (
        f"【参考资料】\n{context}\n\n"
        f"【学生问题】\n{question}\n\n"
        "请依据上述参考资料回答学生问题。"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


def _build_local_answer(question: str, chunks: List[Dict]) -> str:
    """Create a grounded extractive answer when the remote chat model is unavailable."""
    question_features = text_features(question)
    candidates: list[tuple[float, int, str]] = []
    for source_index, chunk in enumerate(chunks, start=1):
        raw_text = unicodedata.normalize("NFKC", chunk.get("text", ""))
        raw_text = "".join(
            ch if ch == "\n" or unicodedata.category(ch)[0] != "C" else " "
            for ch in raw_text
        )
        text = re.sub(r"[ \t]+", " ", raw_text).strip()
        sentences = re.split(r"(?<=[。！？!?；;])|\n+", text)
        for sentence in sentences:
            sentence = sentence.strip()
            if len(sentence) < 8:
                continue
            features = text_features(sentence)
            overlap = len(question_features & features)
            score = overlap / math.sqrt(max(1, len(question_features) * len(features)))
            candidates.append((score, source_index, sentence))

    candidates.sort(key=lambda item: (item[0], len(item[2])), reverse=True)
    selected: list[tuple[int, str]] = []
    seen: set[str] = set()
    has_relevant_candidate = bool(candidates and candidates[0][0] > 0)
    for score, source_index, sentence in candidates:
        if has_relevant_candidate and score <= 0:
            continue
        dedupe_key = re.sub(r"\s+", "", sentence)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        selected.append((source_index, sentence[:320]))
        if len(selected) == 3:
            break

    if not selected:
        return "抱歉，已检索到课程资料，但没有找到可直接回答该问题的有效内容。"

    lines = ["根据已入库的课程资料，相关内容如下："]
    lines.extend(f"{index}. {sentence} [来源{source_index}]" for index, (source_index, sentence) in enumerate(selected, 1))
    lines.append("以上内容由本地知识库检索生成，可结合标注的来源进一步查看原文。")
    return "\n\n".join(lines)


# 大模型不可用时，回答会退化成上面这种逐条摘录。它和「配置成本地抽取式」在界面上
# 长得一模一样，曾导致部署后「回答又变成一条一条的」却无从判断是配置问题还是网关问题。
LOCAL_FALLBACK_NOTICE = "（大模型服务暂时不可用，以上为知识库原文摘录，未经润色）"


def _warn_local_chat() -> None:
    """记录一条可操作的告警：当前回答不会经 LLM 润色，以及怎么改。"""
    logger.warning(
        "CHAT_BACKEND=local：本次回答为知识库检索摘录（逐条罗列，非自然语言）。"
        "需要大模型润色请在 backend/.env 设置 CHAT_BACKEND=auto，并配好 LLM_API_KEY / LLM_BASE_URL。"
    )


async def _answer_with_configured_backend(question: str, chunks: List[Dict]) -> tuple[str, bool]:
    """按配置生成回答，返回 ``(回答文本, 是否由 LLM 生成)``。

    第二个返回值决定是否需要做忠实度校验：本地抽取式回答本就是原文摘录，无需校验。
    """
    backend = settings.CHAT_BACKEND
    if backend == "local":
        _warn_local_chat()
        return _build_local_answer(question, chunks), False
    try:
        return await llm.chat(_build_messages(question, _build_context(chunks))), True
    except OllamaError as exc:
        if backend != "auto":
            raise
        logger.warning("远程问答服务不可用，已切换本地资料回答：%s", exc)
        # 显式告知用户这是降级结果，否则「一条一条的回答」看起来像功能坏了
        return f"{_build_local_answer(question, chunks)}\n\n{LOCAL_FALLBACK_NOTICE}", False


def _safe_save(user_id: str, question: str, answer: str, sources: List[Dict],
               status: str = "auto_answered", term_id: str | None = None) -> None:
    """保存问答记录，失败不影响主流程。

    status：auto_answered 自动回答 / forwarded 流转教师（检索无资料时）。
    """
    try:
        with session_scope() as session:
            db.ensure_user(session, user_id)
            db.save_qa_record(session, user_id, question, answer, sources,
                              status=status, term_id=term_id)
            # 「勤学好问」等问答类成就：提问落库后立即判定
            if term_id and user_id != "anonymous":
                evaluate_badges(session, user_id, term_id)
    except Exception:
        pass


_NO_CONTEXT_MSG = (
    "抱歉，知识库中暂无相关资料，我无法回答这个问题。"
    "请先在“知识库管理”中上传课程文件（PDF / DOCX / PPTX / XLSX / XLS / HTML / TXT）。"
)


def _needs_grounding_notice(answer: str, chunks: List[Dict], used_llm: bool) -> bool:
    """LLM 润色后的回答是否脱离了原材料（需要追加告警）。"""
    if not used_llm or not answer.strip():
        return False
    if is_grounded(answer, chunks):
        return False
    logger.warning("回答与课程资料吻合度低于阈值 %.2f，已追加告警", settings.RAG_GROUNDING_MIN)
    return True


async def answer_question(question: str, user_id: str = "anonymous",
                          term_id: str | None = None) -> Dict:
    """非流式 RAG 问答，返回 ``{"answer": str, "sources": [...]}``。

    ``term_id`` 限定检索范围与问答记录归属，只引用本学期的课程资料。
    """
    chunks = await rag_retrieval.retrieve(question, settings.TOP_K, term_id)
    if not chunks:
        _safe_save(user_id, question, _NO_CONTEXT_MSG, [], status="forwarded", term_id=term_id)
        return {"answer": _NO_CONTEXT_MSG, "sources": []}

    answer, used_llm = await _answer_with_configured_backend(question, chunks)
    if not answer.strip():
        answer = "抱歉，本次未能生成有效回答，请稍后重试。"
    elif _needs_grounding_notice(answer, chunks, used_llm):
        # 与流式链路口径一致：不拦截回答，只在末尾附一行提示，并一并落库供教师复核
        answer = f"{answer}\n\n{LOW_GROUNDING_NOTICE}"
    sources = _build_sources(chunks)
    _safe_save(user_id, question, answer, sources, status="auto_answered", term_id=term_id)
    return {"answer": answer, "sources": sources}


async def answer_question_stream(
    question: str, user_id: str = "anonymous", term_id: str | None = None
) -> AsyncGenerator[Dict, None]:
    """流式 RAG 问答，依次产出事件 dict：

    - ``{"type": "status", "content": "..."}``（检索阶段的进度提示，首个 token 到达即可清除）
    - ``{"type": "sources", "sources": [...]}``
    - ``{"type": "token", "content": "..."}``（可能多次）
    - ``{"type": "notice", "level": "warning", "content": "..."}``（可选，吻合度过低时）
    - ``{"type": "done"}``
    """
    # 混合检索含一次阻塞的意图拆解 LLM 往返，首 token 会被推后 1~3 秒，
    # 先吐一个状态事件避免页面空等（旧前端忽略该事件也不会报错）。
    yield {"type": "status", "content": "正在理解问题…"}
    chunks = await rag_retrieval.retrieve(question, settings.TOP_K, term_id)
    sources = _build_sources(chunks)
    yield {"type": "sources", "sources": sources}

    if not chunks:
        yield {"type": "token", "content": _NO_CONTEXT_MSG}
        yield {"type": "done"}
        _safe_save(user_id, question, _NO_CONTEXT_MSG, [], status="forwarded", term_id=term_id)
        return

    collected: List[str] = []
    used_llm = False
    if settings.CHAT_BACKEND == "local":
        _warn_local_chat()
        answer = _build_local_answer(question, chunks)
        collected.append(answer)
        yield {"type": "token", "content": answer}
    else:
        messages = _build_messages(question, _build_context(chunks))
        try:
            async for piece in llm.chat_stream(messages):
                collected.append(piece)
                yield {"type": "token", "content": piece}
            used_llm = True
        except OllamaError as exc:
            if settings.CHAT_BACKEND != "auto" or collected:
                raise
            logger.warning("远程流式问答不可用，已切换本地资料回答：%s", exc)
            answer = _build_local_answer(question, chunks)
            collected.append(answer)
            yield {"type": "token", "content": answer}
            # 与非流式口径一致：明确告知这是降级摘录，而非模型润色后的回答
            yield {"type": "notice", "level": "warning", "content": LOCAL_FALLBACK_NOTICE}

    # token 已实时吐完（打字机效果不打断），此处再统一校验忠实度
    final_answer = "".join(collected)
    if _needs_grounding_notice(final_answer, chunks, used_llm):
        final_answer = f"{final_answer}\n\n{LOW_GROUNDING_NOTICE}"
        yield {"type": "notice", "level": "warning", "content": LOW_GROUNDING_NOTICE}

    _safe_save(user_id, question, final_answer, sources,
               status="auto_answered", term_id=term_id)
    yield {"type": "done"}

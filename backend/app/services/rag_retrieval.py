"""混合检索：意图拆解 -> 语义通道 + 字面通道 -> RRF 融合。

解决的问题：原先只有一条「向量相似度」通道，而离线兜底向量是字符 n-gram 哈希，
纯字面、零语义——问「课程基本信息」时，它与「《智能体应用开发》课程导论 64学时」
几乎不共享字符二元组，于是把考试大纲、提示工程等无关切片排在前面。

三条改进叠加：

1. **意图拆解**：先让大模型把笼统的问题拆成若干具体子查询，并抽出应当字面命中的
   关键词（「课程基本信息」-> 课程名称 / 学时学分 / 授课对象 + 关键词「学时」「学分」）。
   这一步必须可失败——超时、非 JSON、网关不可达一律静默退化为
   「原问题单查询 + 正则抽关键词」，保证断网时检索链路依然工作。
2. **字面通道**：直接用 Chroma 的 ``$contains`` 找正文含关键词的切片。不依赖任何
   向量，是「问学时就该找到写着学时的那页」的硬兜底。
3. **RRF 融合**：``score(d) = Σ 1/(k + rank_d)``。只用**排名**不用分数，从而规避
   「语义余弦分 0.19」与「字面命中（无分数）」量纲不可比的问题。

对外只暴露 :func:`retrieve`，返回结构与 ``vector_store.similarity_search`` 同构，
因此 :mod:`app.services.rag_service` 只需替换一行调用。
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Dict, List, Optional, Tuple

from app.core import llm
from app.core.config import settings
from app.core.embeddings import OllamaError
from app.db import vector_store

logger = logging.getLogger("yzt")

# 意图拆解 Prompt：只做「问题改写」，不允许回答问题本身，输出严格 JSON
_INTENT_PROMPT = (
    "你是检索助手。请把用户的课程提问改写成便于在课程资料中检索的形式。"
    "只输出一个 JSON 对象，不要任何解释、不要 Markdown 代码块。格式：\n"
    '{{"subqueries": ["...", "..."], "keywords": ["...", "..."]}}\n'
    "要求：\n"
    "1. subqueries：把问题拆成 {sub_max} 条以内更具体的检索式，覆盖问题可能涉及的各个方面。"
    "例如「课程基本信息」应拆为「课程名称与授课对象」「课程学时与学分」「课程目标与考核方式」。\n"
    "2. keywords：{kw_max} 个以内**一定会原样出现在资料里**的短词（2~6 字），"
    "用于字面匹配，如「学时」「学分」「考核方式」。不要出现「基本信息」这类概括性词。\n"
    "3. 不要回答问题，只做改写。"
)

# 正则兜底抽词：连续中文串 / 英文标识符。中文不分词，改用滑窗切 2~4 字短词，
# 因为字面通道要的是「资料里会原样出现的短词」，整句长串反而必然零命中。
_CN_RUN_RE = re.compile(r"[一-鿿]{2,}")
_EN_WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{1,}")
# 疑问/指代片段：先从问题里剔除，再做滑窗。否则「这门课多少学时」会切出
# 这门课/门课多/课多少/多少学 一串噪声，真正该用的「学时」反被数量上限挤掉。
_NOISE_RE = re.compile(
    r"这门课|这门|这个|那个|多少|什么样|什么|怎么样|怎么|怎样|哪些|哪个|"
    r"为什么|如何|是否|能否|可以|请问|一下|我想|我要|了解|介绍|告诉我|老师|同学"
)
# 中文停用词：这类词在任何资料里都可能出现，作为字面关键词只会引入噪声
_STOPWORDS = {
    "什么", "怎么", "哪些", "如何", "为什么", "可以", "需要", "介绍", "请问",
    "这个", "那个", "一下", "我们", "老师", "同学", "问题", "信息", "内容", "相关",
}


def _regex_keywords(question: str) -> List[str]:
    """正则兜底：从问题中抽取可用于字面匹配的短词（意图拆解失败时使用）。"""
    keywords: List[str] = []
    # 先剔除疑问/指代片段，剩下的连续中文串更接近真正的检索词
    cleaned = _NOISE_RE.sub(" ", question)
    for run in _CN_RUN_RE.findall(cleaned):
        # 长中文串按 2~4 字滑窗切分，短串直接用
        if len(run) <= 4:
            candidates = [run]
        else:
            candidates = [run[i:i + 3] for i in range(len(run) - 2)]
        keywords.extend(c for c in candidates if c not in _STOPWORDS)
    keywords.extend(_EN_WORD_RE.findall(question))
    # 去重并保序
    seen: set[str] = set()
    unique = [k for k in keywords if not (k in seen or seen.add(k))]
    return unique[: settings.RAG_KEYWORD_MAX]


def _parse_intent(raw: str) -> Tuple[List[str], List[str]]:
    """解析模型返回的 JSON；容忍代码块包裹与前后多余文字。"""
    text = raw.strip()
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("意图拆解未返回 JSON")
    data = json.loads(match.group(0))
    subqueries = [str(s).strip() for s in (data.get("subqueries") or []) if str(s).strip()]
    keywords = [str(k).strip() for k in (data.get("keywords") or []) if str(k).strip()]
    return (subqueries[: settings.RAG_SUBQUERY_MAX], keywords[: settings.RAG_KEYWORD_MAX])


async def decompose(question: str) -> Tuple[List[str], List[str]]:
    """意图拆解，返回 ``(子查询列表, 字面关键词列表)``。

    任何异常（超时 / 网关不可达 / 非 JSON）都不向外抛：退化为
    「无子查询 + 正则抽关键词」，调用方无需关心大模型是否可用。
    """
    fallback = ([], _regex_keywords(question))
    if settings.CHAT_BACKEND == "local":
        return fallback
    prompt = _INTENT_PROMPT.format(
        sub_max=settings.RAG_SUBQUERY_MAX, kw_max=settings.RAG_KEYWORD_MAX
    )
    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": question},
    ]
    try:
        raw = await asyncio.wait_for(llm.chat(messages), timeout=settings.RAG_INTENT_TIMEOUT)
        subqueries, keywords = _parse_intent(raw)
    except (asyncio.TimeoutError, OllamaError, ValueError, json.JSONDecodeError) as exc:
        logger.warning("意图拆解不可用，已退化为原问题检索：%s", exc)
        return fallback
    except Exception as exc:  # 意图拆解是增强项，绝不能因它让答疑整体失败
        logger.warning("意图拆解异常，已退化为原问题检索：%s", exc)
        return fallback
    return subqueries, (keywords or _regex_keywords(question))


def _chunk_key(chunk: Dict) -> Tuple[str, int, str]:
    """去重键：同一份资料的同一页同一段正文视为同一个切片。"""
    text = re.sub(r"\s+", "", chunk.get("text", ""))[:64]
    return (str(chunk.get("doc", "")), int(chunk.get("page") or 0), text)


def _fuse(channels: List[List[Dict]], top_k: int) -> List[Dict]:
    """RRF 融合多路检索结果：``score(d) = Σ 1/(k + rank_d)``。

    ``rank`` 从 1 开始。命中通道越多、在各通道里排得越靠前，融合分越高。
    保留首次出现的 chunk 原始内容（含语义通道给出的 ``score`` 字段，仅供展示）。
    """
    fusion_k = settings.RAG_FUSION_K
    scores: Dict[Tuple[str, int, str], float] = {}
    payload: Dict[Tuple[str, int, str], Dict] = {}
    for hits in channels:
        for rank, chunk in enumerate(hits, start=1):
            key = _chunk_key(chunk)
            scores[key] = scores.get(key, 0.0) + 1.0 / (fusion_k + rank)
            payload.setdefault(key, chunk)
    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    return [payload[key] for key, _ in ordered[:top_k]]


async def retrieve(question: str, top_k: Optional[int] = None,
                   term_id: Optional[str] = None) -> List[Dict]:
    """混合检索入口，返回与 ``vector_store.similarity_search`` 同构的切片列表。

    :param question: 学生原始提问
    :param top_k: 融合后返回的切片数，缺省取 ``settings.TOP_K``
    :param term_id: 学期隔离；非空时只检索该学期与全学期通用的切片
    """
    top_k = top_k or settings.TOP_K
    subqueries, keywords = await decompose(question)

    # 语义通道：原问题 + 各子查询各跑一次，并发执行以摊平网关往返耗时
    queries = [question, *subqueries]
    semantic = await asyncio.gather(
        *(vector_store.similarity_search(q, top_k, term_id) for q in queries),
        return_exceptions=True,
    )
    channels: List[List[Dict]] = []
    for query, result in zip(queries, semantic):
        if isinstance(result, BaseException):
            logger.warning("语义检索失败（%s）：%s", query, result)
            continue
        channels.append(result)

    # 字面通道：每个关键词一路。Chroma 本地读取虽快，但仍在事件循环外执行，
    # 避免多个学生同时提问时互相阻塞。
    for keyword in keywords:
        hits = await vector_store.keyword_search_async(keyword, top_k, term_id)
        if hits:
            channels.append(hits)

    if not channels:
        return []
    fused = _fuse(channels, top_k)
    logger.info(
        "混合检索：子查询 %d 条、关键词 %d 个、通道 %d 路，融合后 %d 片",
        len(subqueries), len(keywords), len(channels), len(fused),
    )
    return fused

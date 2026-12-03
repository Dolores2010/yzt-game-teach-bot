"""代码题批阅智能体的工具集。

每个工具只做一件事：**收集一项可验证的客观证据**，返回结构化的「观察结果」，
不做任何评分或流转决策——决策统一由 :mod:`app.services.grading_agent` 的
``_decide`` 依据这些观察结果作出。这样拆分的意义在于：工具的输出是确定性的、
可复现的，因而可以用来**否决**大模型的主观判断（见该模块的安全闸）。

**不执行学生代码**：全部为静态分析与文本比对。执行学生代码需要沙箱隔离，
在当前部署环境（无确认可用的容器环境）下不具备安全前提。

全部为本地计算，不外发学生代码，符合「零数据外发」硬性约束。
"""
from __future__ import annotations

import ast
import logging
import re
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.grading import CodeSubmission
from app.db.models.level import Level
from app.services import rag_retrieval
from app.services.code_similarity import calculate_code_similarity

logger = logging.getLogger("yzt")

# 语言推断：按题干/代码中的特征关键字判定，用于选择静态检查策略。
# 只区分「Python」与「其他」——只有 Python 能用标准库 ast 做真正的语法校验。
_PY_HINTS = re.compile(r"^\s*(def |class |import |from .+ import |print\()", re.MULTILINE)
_BRACE_HINTS = re.compile(r"[;{}]")

# 未完成的信号：空实现、占位注释。命中不直接扣分，而是作为证据交给模型与安全闸。
_TODO_RE = re.compile(r"\b(TODO|FIXME|XXX|待实现|待补充|你的代码|your code here)\b", re.IGNORECASE)
_ONLY_COMMENT_RE = re.compile(r"^\s*(#|//|/\*|\*|$)")

#: 从课程资料检索评分要点时的默认分档数
_FALLBACK_CRITERIA_COUNT = 3


def detect_language(code: str, question_title: str = "") -> str:
    """推断提交代码的语言，返回 ``"python"`` 或 ``"other"``。

    只做粗粒度判定：静态检查里唯一需要精确语言的是 Python 的 AST 解析，
    其余语言统一走括号配对检查，误判的代价仅是少一项证据。
    """
    blob = f"{code}\n{question_title}"
    if _PY_HINTS.search(code) and not _BRACE_HINTS.search(code):
        return "python"
    if re.search(r"\bpython\b", blob, re.IGNORECASE) and not _BRACE_HINTS.search(code):
        return "python"
    return "other"


def fetch_rubric(level: Optional[Level]) -> List[Dict[str, Any]]:
    """读取关卡配置里由课程组长填写的评分要点。

    存放于 ``Level.question["rubric"]``（自由 JSON，无需后端 schema 变更），
    形如 ``[{"name": "正确实现插入逻辑", "maxScore": 10}, ...]``。
    未配置时返回空列表，由 :func:`retrieve_rubric` 兜底。
    """
    if not level or not isinstance(level.question, dict):
        return []
    raw = level.question.get("rubric")
    if not isinstance(raw, list):
        return []
    criteria: List[Dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()
        if not name:
            continue
        try:
            max_score = int(item.get("maxScore", 0))
        except (TypeError, ValueError):
            max_score = 0
        criteria.append({"name": name, "maxScore": max(0, max_score)})
    return criteria


async def retrieve_rubric(question_title: str, max_score: int,
                          term_id: Optional[str] = None) -> Dict[str, Any]:
    """组长未配置评分要点时，从课程资料检索评分依据。

    复用课堂小助手的混合检索（:func:`app.services.rag_retrieval.retrieve`），
    把与题目相关的课程资料片段取回来作为评分依据，并按满分均分出一组通用要点。

    返回 ``{"criteria": [...], "sources": [...], "hit": bool}``。检索失败或无
    命中时 ``hit=False``——此时智能体**没有评分依据**，安全闸会强制流转教师。
    """
    result: Dict[str, Any] = {"criteria": [], "sources": [], "hit": False}
    if not question_title.strip():
        return result
    try:
        chunks = await rag_retrieval.retrieve(question_title, term_id=term_id)
    except Exception as exc:  # 检索是兜底手段，失败不能让批阅整体崩掉
        logger.warning("评分要点检索失败，将按「无评分依据」处理：%s", exc)
        return result
    if not chunks:
        return result

    result["sources"] = [
        {"doc": chunk.get("doc", ""), "page": chunk.get("page") or None}
        for chunk in chunks[:3]
    ]
    result["excerpts"] = [str(chunk.get("text", ""))[:400] for chunk in chunks[:3]]
    # 无人工要点时给一组通用分档，模型据此结合上面的资料片段逐项评分
    share = max(1, max_score // _FALLBACK_CRITERIA_COUNT)
    result["criteria"] = [
        {"name": "题目要求的核心功能是否实现", "maxScore": share},
        {"name": "边界与异常情况是否处理", "maxScore": share},
        {"name": "代码可读性与规范性", "maxScore": max(0, max_score - 2 * share)},
    ]
    result["hit"] = True
    return result


def static_check(code: str, language: str) -> Dict[str, Any]:
    """静态检查：语法是否成立、是否为空实现、是否残留占位符。

    Python 走标准库 ``ast.parse``（真正的语法校验）；其余语言无法在不引入第三方
    解析器的前提下做语法分析，退化为括号/花括号配对检查，因此 ``syntaxOk`` 对
    非 Python 语言只是弱信号，安全闸据此区别对待。
    """
    stripped = code.strip()
    observation: Dict[str, Any] = {
        "language": language,
        "lineCount": len([ln for ln in code.splitlines() if ln.strip()]),
        "charCount": len(stripped),
        "syntaxOk": True,
        "syntaxError": None,
        "syntaxChecked": language == "python",
        "emptyBodies": 0,
        "hasTodo": bool(_TODO_RE.search(code)),
        "onlyComments": bool(stripped) and all(
            _ONLY_COMMENT_RE.match(ln) for ln in code.splitlines() if ln.strip()
        ),
    }
    if not stripped:
        observation["syntaxOk"] = False
        observation["syntaxError"] = "提交内容为空"
        return observation

    if language == "python":
        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            observation["syntaxOk"] = False
            observation["syntaxError"] = f"第 {exc.lineno} 行：{exc.msg}"
            return observation
        # 函数体只有 pass / ... / 文档串 => 空实现
        empty = 0
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            body = [n for n in node.body if not (isinstance(n, ast.Expr)
                                                 and isinstance(n.value, ast.Constant)
                                                 and isinstance(n.value.value, str))]
            if not body or all(isinstance(n, ast.Pass) or (
                isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
                and n.value.value is Ellipsis
            ) for n in body):
                empty += 1
        observation["emptyBodies"] = empty
        return observation

    # 非 Python：括号配对（不做词法分析，字符串字面量里的括号也会计入，
    # 因此只在明显不配对时判失败，作为弱信号使用）
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: List[str] = []
    for ch in code:
        if ch in "([{":
            stack.append(ch)
        elif ch in pairs:
            if not stack or stack.pop() != pairs[ch]:
                observation["syntaxOk"] = False
                observation["syntaxError"] = "括号不配对"
                return observation
    if stack:
        observation["syntaxOk"] = False
        observation["syntaxError"] = "存在未闭合的括号"
    return observation


def template_diff(code: str, template: str) -> Dict[str, Any]:
    """量化学生在代码模板基础上写了多少。

    ``diff = 1 - 相似度``，相似度复用查重的归一化字符 n-gram Jaccard
    （:func:`app.services.code_similarity.calculate_code_similarity`），
    它对改缩进/换行/改注释这类伪装不敏感，正适合判断「是不是原样交回模板」。

    没有配置模板时 ``applicable=False``，该项证据不参与决策。
    """
    if not (template or "").strip():
        return {"applicable": False, "diff": None}
    similarity = calculate_code_similarity(code, template)
    return {
        "applicable": True,
        "similarity": round(similarity, 4),
        "diff": round(1.0 - similarity, 4),
    }


def peer_similarity(db: Session, submission: CodeSubmission) -> Dict[str, Any]:
    """与同一关卡、同一学期其他学生的提交比对，取最高相似度。

    只在批阅上下文内做本地计算，**不写入查重库、不外发**。它的作用不是替代查重，
    而是给批阅智能体一个「这份代码可能不是本人独立完成」的红旗——命中即强制
    流转教师，学术诚信的判定不交给模型。
    """
    others = db.execute(
        select(CodeSubmission).where(
            CodeSubmission.levelId == submission.levelId,
            CodeSubmission.termId == submission.termId,
            CodeSubmission.studentId != submission.studentId,
        )
    ).scalars().all()
    if not others:
        return {"comparedCount": 0, "maxSimilarity": 0.0, "peerName": None}

    best = 0.0
    peer: Optional[CodeSubmission] = None
    for other in others:
        score = calculate_code_similarity(submission.code, other.code)
        if score > best:
            best, peer = score, other
    return {
        "comparedCount": len(others),
        "maxSimilarity": round(best, 4),
        "peerName": peer.studentName if peer else None,
    }

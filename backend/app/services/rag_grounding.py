"""回答忠实度校验：判断 LLM 润色后的回答是否仍贴着课程资料。

动机：课堂小助手的回答经 LLM 整合润色后更像人话，但也带来「模型自由发挥」
的风险。本模块用纯字面特征（字符 2-gram + ASCII 词）度量回答对检索上下文的
覆盖程度——忠实改写会大量复用原文术语，覆盖率天然偏高；凭空编造的句子几乎
没有原文特征支撑，覆盖率会明显掉下来。

刻意不引入语义模型：本项目 Embedding 默认为本地字面实现，再叠一层语义模型
既违反「不引入未经评估的依赖」，也会把一次问答的开销翻倍。字面覆盖率对
「整段编造」这个主要风险已足够敏感。
"""
from __future__ import annotations

import re
from typing import Dict, List

from app.core.config import settings

# 回答里的行内引用标记（[来源3]），不参与覆盖率计算
_SOURCE_MARK_RE = re.compile(r"\[\s*来源\s*\d+\s*\]")
# 句子切分：中英文句读 + 换行
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？!?；;])|\n+")
# 短于该长度的碎句（标题、过渡语）不具统计意义，跳过
_MIN_SENTENCE_LEN = 8
# 拒答句豁免：与 SYSTEM_PROMPT 中规定的拒答措辞对齐。
# 拒答本身不含需要核实的事实主张，且天然与资料无字面重叠——若不豁免，
# 「资料中没有涉及……」这类**正确**回答反而会被打上吻合度低的告警。
_REFUSAL_RE = re.compile(
    r"无法回答|没有涉及|未涉及|暂无相关资料|资料中没有|资料里没有|没有找到"
)

# 低吻合度提示语：同时用于 SSE 事件与落库正文，保持前后端口径一致
LOW_GROUNDING_NOTICE = "本回答与课程资料吻合度较低，请以下方参考资料原文为准。"


def text_features(text: str) -> set[str]:
    """提取文本的字面特征：字符 2-gram + ASCII 单词。

    中文无分词、英文按词，兼顾「数据结构」这类术语与 ``for`` / ``O(n)`` 这类标识符。
    """
    normalized = "".join(ch.lower() for ch in text if ch.isalnum())
    features = {normalized[i:i + 2] for i in range(max(0, len(normalized) - 1))}
    features.update(re.findall(r"[a-z0-9_]+", text.lower()))
    return {feature for feature in features if feature}


def _context_features(chunks: List[Dict]) -> set[str]:
    """把全部检索片段的文本并成一个特征集合。"""
    features: set[str] = set()
    for chunk in chunks:
        features |= text_features(chunk.get("text", ""))
    return features


def grounding_ratio(answer: str, chunks: List[Dict]) -> float:
    """回答对检索上下文的字面覆盖率（0~1），按句长加权。

    逐句计算「该句特征能在上下文中找到的比例」，再以句长为权重取加权平均——
    长句权重更高，避免一句短套话拉高整体分数。无有效句子时返回 1.0（视为通过，
    不对「抱歉，资料中未涉及」这类拒答句误报）。
    """
    context_features = _context_features(chunks)
    if not context_features:
        return 0.0

    plain = _SOURCE_MARK_RE.sub("", answer)
    total_weight = 0.0
    weighted_sum = 0.0
    for sentence in _SENTENCE_SPLIT_RE.split(plain):
        sentence = (sentence or "").strip()
        if len(sentence) < _MIN_SENTENCE_LEN:
            continue
        features = text_features(sentence)
        if not features:
            continue
        weight = float(len(sentence))
        weighted_sum += weight * (len(features & context_features) / len(features))
        total_weight += weight

    if total_weight == 0:
        return 1.0
    return weighted_sum / total_weight


def is_grounded(answer: str, chunks: List[Dict]) -> bool:
    """回答是否可视为忠于课程资料。

    拒答句直接放行（见 :data:`_REFUSAL_RE`）；其余按字面覆盖率与
    ``settings.RAG_GROUNDING_MIN`` 比较。
    """
    if _REFUSAL_RE.search(answer):
        return True
    return grounding_ratio(answer, chunks) >= settings.RAG_GROUNDING_MIN

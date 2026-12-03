"""代码相似度计算（Dolos 不可用时的降级通道）与代码样板剔除。

从 :mod:`app.services.plagiarism_service` 拆出，原因有二：一是该文件已远超
300 行上限；二是这里的算法有明确的独立语义——**只衡量「两份代码是否共享连续文
字」**，与报告端 ``_report_ngrams`` 同一套口径（字符 n-gram Jaccard）。

本模块只接受「文本」不接受「路径」，读盘由调用方负责，以避免与
``plagiarism_service`` 形成循环导入。全部为本地纯计算，不外发学生代码。
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Set, Tuple

from app.core.config import settings

# n-gram 长度。取 6 而非报告端的 5：代码字符集小、结构重复度高（缩进、括号、
# 关键字），窗口太短会让无关代码共享大量 3~4 字片段而虚高。
_CODE_NGRAM_K = 6
# 单文件参与比对的归一化后字符上限，防止个别巨型文件拖垮两两比对。
_CODE_MAX_CHARS = 200_000
# 参与样板统计的最短行（归一化后），过滤掉 "}"、"return" 一类无信息的短行。
_BOILERPLATE_MIN_LINE = 8
# 做样板统计所需的最少作业份数。样本太小时「高频」没有统计意义：3 份里有 2 份
# 相同就达到 0.50，而那两份恰恰最可能是一对抄袭。
_BOILERPLATE_MIN_DOCS = 5

# 块注释：C 系 /* */、HTML <!-- -->、Python 三引号文档串。
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/|<!--.*?-->|'''.*?'''|\"\"\".*?\"\"\"", re.DOTALL)
# C 预处理指令：以 # 开头但**不是注释**，不能按 Python 行注释剔除
# （#include / #define 被误删会连带抹掉 C/C++ 作业的大量有效文本）。
_C_PREPROCESSOR = re.compile(
    r"#\s*(include|define|undef|ifdef|ifndef|if|else|elif|endif|pragma|error|line)\b"
)


def _strip_line_comment(line: str) -> str:
    """截掉行尾注释（``//`` 与非预处理指令的 ``#``）。

    不做词法分析，因此字符串字面量里的 ``//``（如 URL）也会被截断。这对比对是
    **对称**的——两侧受同样处理，不引入方向性偏差，故按降级通道的定位可接受。
    """
    cut = len(line)
    slash = line.find("//")
    if slash >= 0:
        cut = slash
    hash_at = line.find("#")
    if 0 <= hash_at < cut and not _C_PREPROCESSOR.match(line, hash_at):
        cut = hash_at
    return line[:cut]


def _normalize_line(line: str) -> str:
    """单行归一化：去行尾注释 + 去全部空白。"""
    return re.sub(r"\s+", "", _strip_line_comment(line))


def normalize_code(text: str, boilerplate: Optional[Set[str]] = None) -> str:
    """代码归一化：去注释 → 逐行剔除样板行 → 去全部空白 → 截断。

    去空白使「只调了缩进/换行」的伪装失效；剔除样板行使教师下发的公共代码不参与
    比对（见 :func:`collect_boilerplate_lines`）。
    """
    if not text:
        return ""
    kept: List[str] = []
    for raw in _BLOCK_COMMENT.sub("\n", text).splitlines():
        line = _normalize_line(raw)
        if not line or (boilerplate and line in boilerplate):
            continue
        kept.append(line)
    return "".join(kept)[:_CODE_MAX_CHARS]


def code_ngrams(text: str, boilerplate: Optional[Set[str]] = None) -> Set[str]:
    """归一化代码的字符 n-gram 集合；过短则返回空集（相似度记 0）。"""
    normalized = normalize_code(text, boilerplate)
    if len(normalized) < _CODE_NGRAM_K:
        return set()
    return {
        normalized[i:i + _CODE_NGRAM_K]
        for i in range(len(normalized) - _CODE_NGRAM_K + 1)
    }


def calculate_code_similarity(text1: str, text2: str,
                              boilerplate: Optional[Set[str]] = None) -> float:
    """两份代码的相似度 = 归一化后字符 n-gram 的 Jaccard 重叠率（0–1）。

    **绝不能用字符集合 Jaccard**（``set(text1) & set(text2)``）：那衡量的是「两边
    用到的不同字符是否一致」，而同一门语言的任意两份源码字符表几乎完全相同，
    恒落在 0.9~1.0，毫不相干的两份作业也会报 100%——这正是查重准确率极低的根因。
    改用 n-gram 后，只有**真正共享连续文字**才得高分。
    """
    set1 = code_ngrams(text1, boilerplate)
    set2 = code_ngrams(text2, boilerplate)
    if not set1 or not set2:
        return 0.0
    intersection = len(set1 & set2)
    if not intersection:
        return 0.0
    return intersection / (len(set1) + len(set2) - intersection)


def collect_boilerplate_lines(texts: Dict[str, str]) -> Set[str]:
    """跨作业高频出现的代码行集合（归一化形态），比对前剔除。

    「半数以上作业都有这一行」即视为教师下发的框架代码或公共样板——与报告端
    ``build_boilerplate`` 同一思路，只是粒度由「句」换成「行」。作业份数不足
    :data:`_BOILERPLATE_MIN_DOCS` 时样本太小，不做统计（见该常量说明）。
    """
    total = len(texts)
    if total < _BOILERPLATE_MIN_DOCS:
        return set()
    df: Counter = Counter()
    for text in texts.values():
        seen = {
            line for line in (
                _normalize_line(raw)
                for raw in _BLOCK_COMMENT.sub("\n", text or "").splitlines()
            ) if len(line) >= _BOILERPLATE_MIN_LINE
        }
        for line in seen:
            df[line] += 1
    threshold = settings.PLAGIARISM_BOILERPLATE_DF
    return {line for line, count in df.items() if count / total >= threshold}


def select_shared_code_files(texts: Dict[str, str],
                             file_to_student: Dict[str, str]) -> Set[str]:
    """挑出「几乎人手一份且内容完全相同」的整份文件，返回其路径集合供调用方剔除。

    教师统一下发的框架文件、公共头文件在任意两名学生之间都是 100% 命中，而学生对
    的代码相似度取的是**对内最大值**，一份这样的公共文件就足以把全班两两钉死在
    100%。整份剔除比稀释均值更准：它只拿掉确实不属于学生的部分，不会把「十份文件
    里抄了一份」摊薄成低分而漏检。

    阈值单独取 :data:`~app.core.config.Settings.PLAGIARISM_SHARED_FILE_DF`（0.90）而
    非行级的 0.50：下发框架几乎人手一份，而「一半人交了同一份文件」更可能是抄袭，
    按 0.50 剔除会把最硬的证据当样板删掉（实测 4 人样本中确实误删了一对抄袭文件）。
    """
    students = {sid for sid in file_to_student.values() if sid}
    if len(students) < _BOILERPLATE_MIN_DOCS:
        return set()
    holders: Dict[str, Set[str]] = defaultdict(set)
    digests: Dict[str, str] = {}
    for path, text in texts.items():
        normalized = normalize_code(text)
        if len(normalized) < _CODE_NGRAM_K:
            continue  # 空文件/近空文件不参与，否则会被聚成同一份「样板」
        digest = hashlib.sha1(normalized.encode("utf-8")).hexdigest()
        digests[path] = digest
        student = file_to_student.get(path)
        if student:
            holders[digest].add(student)
    threshold = settings.PLAGIARISM_SHARED_FILE_DF
    shared = {
        digest for digest, owners in holders.items()
        if len(owners) / len(students) >= threshold
    }
    return {path for path, digest in digests.items() if digest in shared}


def pairwise_fallback(texts: Dict[str, str]) -> Dict[Tuple[str, str], float]:
    """Dolos 降级：对给定的 ``{路径: 文本}`` 两两计算代码相似度。

    先统计一次样板行再比对，避免公共框架代码把所有对整体抬高。
    """
    boilerplate = collect_boilerplate_lines(texts)
    grams = {path: code_ngrams(text, boilerplate) for path, text in texts.items()}
    paths = list(grams.keys())
    result: Dict[Tuple[str, str], float] = {}
    for i in range(len(paths)):
        set1 = grams[paths[i]]
        if not set1:
            continue
        for j in range(i + 1, len(paths)):
            set2 = grams[paths[j]]
            if not set2:
                continue
            intersection = len(set1 & set2)
            if intersection:
                result[(paths[i], paths[j])] = (
                    intersection / (len(set1) + len(set2) - intersection)
                )
    return result

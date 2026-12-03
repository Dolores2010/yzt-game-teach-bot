"""文档解析编排与文本切片（Chunking）。

职责分两层：
- **格式嗅探 + 派发**：``process_document`` 读文件头判定真实格式，再交给
  :mod:`app.services.doc_parsers` 里对应的解析器；
- **切片**：``chunk_blocks`` 按「标题 + 段落」混合策略合并为切片，
  单个切片 token 数控制在 ``settings.CHUNK_MIN_TOKENS ~ CHUNK_MAX_TOKENS``。

判定依据是**文件内容而非扩展名**：教务系统导出的「课程标准.doc」实际是 HTML、
「教学日历.xls」是 Excel 97-2003 二进制，按扩展名派发会把两者都交给错的解析器。
支持 PDF / DOCX / PPTX / XLSX / XLS / HTML / TXT（见 ``settings.SUPPORTED_EXTENSIONS``）。

所有路径均使用 :class:`pathlib.Path`。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List

from app.core.config import settings
from app.services import doc_parsers as parsers

# 用于嗅探的头部字节数：够读到 OOXML 的 zip 目录签名与 HTML 的 <head> 关键标签
_SNIFF_BYTES = 4096
# HTML 特征：头部出现任一即判为网页导出（部分系统会在前面加字面量前缀，故用搜索而非前缀匹配）
_HTML_HINTS = (
    b"<!doctype html", b"<html", b"<head", b"<body", b"<table",
    b"xmlns:o=\"urn:schemas-microsoft-com:office", b"xmlns:w=\"urn:schemas-microsoft-com:office",
)


class DocumentParseError(RuntimeError):
    """文档解析失败（无法识别格式 / 内容为空 / 解析异常）。"""


_CJK_RE = re.compile(r"[一-鿿㐀-䶿]")
_WORD_RE = re.compile(r"[A-Za-z0-9]+")
# 句子切分：在中英文句末标点或换行之后断开
_SENT_SPLIT_RE = re.compile(r"(?<=[。！？!?；;\.\n])")
# 标题启发式模式
_HEADING_PATTERNS = [
    re.compile(r"^第[一二三四五六七八九十百零\d]+[章节讲部分篇]"),
    re.compile(r"^\d+(\.\d+)*[、\.\s]"),
    re.compile(r"^#{1,6}\s"),
    re.compile(r"^[（(]?[一二三四五六七八九十][)）、.]"),
]


# ----------------------------- token 估算 -----------------------------
def estimate_tokens(text: str) -> int:
    """粗略估算 token 数：CJK 按字 + 英文/数字按词。

    对中英混排足够稳定，无需引入 tiktoken 依赖。
    """
    cjk = len(_CJK_RE.findall(text))
    words = len(_WORD_RE.findall(text))
    return cjk + words


def _looks_like_heading(line: str) -> bool:
    """启发式判断是否为标题：短行 + 常见标题模式。"""
    s = line.strip()
    if not s or len(s) > 40:
        return False
    return any(p.search(s) for p in _HEADING_PATTERNS)


def _split_sentences(text: str, max_tokens: int) -> List[str]:
    """按句切分；对超长无标点片段按字符窗口硬切，避免单句超过上限太多。"""
    raw = [p.strip() for p in _SENT_SPLIT_RE.split(text) if p.strip()]
    out: List[str] = []
    for part in raw:
        if estimate_tokens(part) <= max_tokens:
            out.append(part)
        else:
            step = max(1, max_tokens)  # CJK 1 字 ≈ 1 token
            for i in range(0, len(part), step):
                out.append(part[i:i + step])
    return out or ([text] if text.strip() else [])


# ----------------------------- 切片核心 -----------------------------
def chunk_blocks(blocks: List[Dict], doc_name: str) -> List[Dict]:
    """将文本块（带页码）按“标题 + 段落”混合策略合并为切片。

    ``blocks``: ``[{"text": str, "page": int}]``
    返回：``[{"text": str, "doc": str, "page": int}]``
    """
    min_t = settings.CHUNK_MIN_TOKENS
    max_t = settings.CHUNK_MAX_TOKENS

    chunks: List[Dict] = []
    buf: List[str] = []
    buf_tokens = 0
    buf_page = None

    def flush() -> None:
        nonlocal buf, buf_tokens, buf_page
        text = "\n".join(buf).strip()
        if text:
            chunks.append({"text": text, "doc": doc_name, "page": buf_page or 0})
        buf, buf_tokens, buf_page = [], 0, None

    def append(text: str, page: int) -> None:
        nonlocal buf_tokens, buf_page
        if buf_page is None:
            buf_page = page
        buf.append(text)
        buf_tokens += estimate_tokens(text)

    for block in blocks:
        text = (block.get("text") or "").strip()
        if not text:
            continue
        page = int(block.get("page") or 0)
        tokens = estimate_tokens(text)

        # 1) 超长段落：按句拆分后逐句并入
        if tokens > max_t:
            for sentence in _split_sentences(text, max_t):
                if buf_tokens + estimate_tokens(sentence) > max_t and buf_tokens >= min_t:
                    flush()
                append(sentence, page)
            continue

        # 2) 遇到标题且当前块已达下限：先切，让标题领起新块
        if _looks_like_heading(text) and buf_tokens >= min_t:
            flush()

        # 3) 普通段落：加入后会超上限且当前已达下限 -> 先切
        if buf_tokens + tokens > max_t and buf_tokens >= min_t:
            flush()

        append(text, page)

    flush()
    return chunks


# ----------------------------- 格式嗅探与派发 -----------------------------
def sniff_format(path: Path) -> str:
    """读文件头判定真实格式，返回逻辑格式名。

    扩展名只在 OLE2 分支里作参考：真 OLE2 时扩展名基本可信，
    而 OOXML 与 HTML 必须靠内容区分（否则改名即可骗过判定）。
    """
    with open(path, "rb") as fh:
        head = fh.read(_SNIFF_BYTES)

    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(parsers.ZIP_MAGIC):
        return _sniff_ooxml(path)
    if head.startswith(parsers.OLE2_MAGIC):
        # OLE2 容器：xls/doc/ppt 都是它，靠扩展名细分
        suffix = path.suffix.lower().lstrip(".")
        return suffix if suffix in ("xls", "doc", "ppt") else "ole2"

    lowered = head.lower()
    if any(hint in lowered for hint in _HTML_HINTS):
        return "html"
    if head.lstrip()[:5] == b"{\\rtf":
        return "rtf"
    # 无二进制特征且能当文本解码 -> 纯文本
    if b"\x00" not in head:
        return "text"
    raise DocumentParseError(
        f"无法识别文件的真实格式（{path.name}），请另存为 PDF / DOCX / PPTX 后重新上传"
    )


def _sniff_ooxml(path: Path) -> str:
    """在 OOXML（zip）包内找标志性条目，区分 docx / xlsx / pptx。"""
    import zipfile

    try:
        with zipfile.ZipFile(str(path)) as zf:
            names = set(zf.namelist())
    except Exception as exc:
        raise DocumentParseError(f"文件已损坏或不是有效的 Office 文档：{path.name}") from exc

    if "word/document.xml" in names:
        return "docx"
    if "xl/workbook.xml" in names:
        return "xlsx"
    if "ppt/presentation.xml" in names:
        return "pptx"
    # 空壳或仅含主题的文档：退回扩展名，交给解析器报出具体问题
    suffix = path.suffix.lower().lstrip(".")
    return suffix if suffix in ("docx", "xlsx", "pptx") else "ooxml"


_PARSERS = {
    "pdf": parsers.parse_pdf,
    "docx": parsers.parse_docx,
    "pptx": parsers.parse_pptx,
    "xlsx": parsers.parse_xlsx,
    "xls": parsers.parse_xls,
    "html": parsers.parse_html,
    "text": parsers.parse_text,
}

# 能识别但无法解析：给出「怎么办」而不是沉默跳过
_UNSUPPORTED = {
    "doc": lambda: parsers.ole2_unsupported_message(".doc"),
    "ppt": lambda: parsers.ole2_unsupported_message(".ppt"),
    "rtf": lambda: "RTF 格式暂不支持入库，请另存为 .docx 后重新上传",
    "ole2": lambda: "该文件是 Office 97-2003 二进制格式，请另存为 .docx / .xlsx / .pptx 后重新上传",
    "ooxml": lambda: "Office 文档内部结构不完整，请另存后重新上传",
}


def process_document(path) -> List[Dict]:
    """解析文件并返回切片列表 ``[{"text", "doc", "page"}]``。

    该函数为同步 CPU 密集逻辑，建议在线程池中调用
    （见路由层的 ``asyncio.to_thread``）。
    """
    path = Path(path)
    if not path.exists():
        raise DocumentParseError(f"文件不存在：{path}")

    fmt = sniff_format(path)
    parser = _PARSERS.get(fmt)
    if parser is None:
        raise DocumentParseError(_UNSUPPORTED[fmt]())

    try:
        blocks = parser(path)
    except ImportError as exc:
        raise DocumentParseError(
            f"缺少解析依赖：{exc}。请先执行 `pip install -r requirements.txt`。"
        ) from exc
    except DocumentParseError:
        raise
    except Exception as exc:
        raise DocumentParseError(f"解析文件失败（{path.name}）：{exc}") from exc

    if not blocks:
        raise DocumentParseError(f"未能从文件中提取到文本：{path.name}")

    return chunk_blocks(blocks, path.name)

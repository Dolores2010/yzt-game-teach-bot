"""各格式文档的正文抽取。

只做一件事：把文件读成「带序号的文本块」``[{"text": str, "page": int}]``，
切片策略与格式判定分别在 :mod:`app.services.document_processor` 里。
按**真实格式**（而非扩展名）区分入口，调用方先嗅探再派发。

``page`` 语义随格式而定：PDF = 页码，PPTX / XLSX / XLS = 幻灯片 / 工作表序号，
DOCX / HTML / TXT = 0（无稳定分页概念，来源只标文档名）。

解析依赖一律在函数内 import，缺失时由调用方转成可操作的提示。
"""
from __future__ import annotations

import html
import re
import unicodedata
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, List

from app.core.config import settings

# OLE2（Word 97-2003 / Excel 97-2003 / PPT 97-2003）的复合文档签名
OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
# OOXML（docx/xlsx/pptx）本质是 zip
ZIP_MAGIC = b"PK\x03\x04"


def _clean_extracted_text(text: str) -> str:
    """规范化兼容字符，剔除 PDF 等格式残留的控制分隔符。"""
    normalized = unicodedata.normalize("NFKC", text or "")
    return "".join(
        ch if ch in {"\n", "\r", "\t"} or unicodedata.category(ch)[0] != "C" else " "
        for ch in normalized
    )


def iter_lines(text: str):
    """逐行产出清洗后的非空行。"""
    text = _clean_extracted_text(text)
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = line.strip()
        if line:
            yield line


def decode_text_bytes(raw: bytes) -> str:
    """按 utf-8-sig -> gb18030 -> latin-1 依次尝试解码。

    教务系统导出的中文 .doc/.html 多为 GBK/GB18030，只试 utf-8 会整篇乱码；
    latin-1 兜底保证任何字节串都能出文本，不至于因编码异常直接解析失败。
    """
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="ignore")


# ----------------------------- PDF / DOCX / PPTX -----------------------------
def parse_pdf(path: Path) -> List[Dict]:
    """PDF：逐页抽取文本，``page`` 记真实页码。"""
    from PyPDF2 import PdfReader

    reader = PdfReader(str(path))
    blocks: List[Dict] = []
    for idx, page in enumerate(reader.pages, start=1):
        for line in iter_lines(page.extract_text() or ""):
            blocks.append({"text": line, "page": idx})
    return blocks


def parse_docx(path: Path) -> List[Dict]:
    """DOCX：逐段落抽取，Word 无稳定分页，``page`` 统一记 0。"""
    import docx

    document = docx.Document(str(path))
    blocks: List[Dict] = []
    for para in document.paragraphs:
        text = _clean_extracted_text(para.text).strip()
        if text:
            blocks.append({"text": text, "page": 0})
    # 表格里往往就是关键信息（教学日历、评分标准），漏掉等于这部分资料没入库
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
            if cells:
                blocks.append({"text": " | ".join(cells), "page": 0})
    return blocks


def parse_pptx(path: Path) -> List[Dict]:
    """PPTX：逐页抽取文本框，``page`` 记幻灯片序号。"""
    from pptx import Presentation

    prs = Presentation(str(path))
    blocks: List[Dict] = []
    for idx, slide in enumerate(prs.slides, start=1):
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False):
                continue
            for line in iter_lines(shape.text_frame.text):
                blocks.append({"text": line, "page": idx})
    return blocks


# ----------------------------- 表格 -----------------------------
def _rows_to_blocks(rows, page: int, sheet_name: str) -> List[Dict]:
    """把一组行（每行是单元格值的序列）转成文本块。

    单元格用 `` | `` 连接：检索时一行是一个完整语义单元，
    问答模型读到「第 3 周 | 智能体基础 | 讲解 + 实验」也能正确引用。
    """
    out: List[Dict] = []
    if sheet_name:
        out.append({"text": f"【{sheet_name}】", "page": page})
    for row in rows:
        cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
        if cells:
            out.append({"text": " | ".join(cells), "page": page})
    return out


def parse_xlsx(path: Path) -> List[Dict]:
    """XLSX：逐工作表读值，``page`` 记工作表序号，表名单独作一条标题块。"""
    from openpyxl import load_workbook

    max_rows = settings.SHEET_MAX_ROWS
    # read_only + data_only：流式读、只取公式的缓存结果，避免大表吃满内存
    workbook = load_workbook(str(path), read_only=True, data_only=True)
    blocks: List[Dict] = []
    try:
        for idx, sheet in enumerate(workbook.worksheets, start=1):
            rows, truncated = [], False
            for i, row in enumerate(sheet.iter_rows(values_only=True)):
                if i >= max_rows:
                    truncated = True
                    break
                rows.append(row)
            blocks.extend(_rows_to_blocks(rows, idx, sheet.title))
            if truncated:
                blocks.append({
                    "text": f"（本表超过 {max_rows} 行，仅索引前 {max_rows} 行）",
                    "page": idx,
                })
    finally:
        workbook.close()
    return blocks


def parse_xls(path: Path) -> List[Dict]:
    """XLS（Excel 97-2003，OLE2）：形状与 XLSX 一致。"""
    import xlrd

    max_rows = settings.SHEET_MAX_ROWS
    book = xlrd.open_workbook(str(path))
    blocks: List[Dict] = []
    for idx, sheet in enumerate(book.sheets(), start=1):
        limit = min(sheet.nrows, max_rows)
        rows = [sheet.row_values(r) for r in range(limit)]
        # xlrd 给的是 float（1.0 / 2025.0），还原成整数更贴近原表观感
        rows = [[_tidy_cell(v) for v in row] for row in rows]
        blocks.extend(_rows_to_blocks(rows, idx, sheet.name))
        if sheet.nrows > limit:
            blocks.append({
                "text": f"（本表超过 {max_rows} 行，仅索引前 {max_rows} 行）",
                "page": idx,
            })
    return blocks


def _tidy_cell(value) -> object:
    """把 xlrd 的浮点单元格还原为整数文本（1.0 -> 1），非数值原样返回。"""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


# ----------------------------- HTML / RTF / 纯文本 -----------------------------
# 这些标签内的文本不是正文，直接丢弃。
# 只列 script/style——不要放 head/meta/link：HTMLParser 对 <meta> 这类自闭标签
# 不发 endtag，靠配对计数会被永久卡在「跳过」状态，把整篇正文一起吞掉。
# head 里本来也没有可见文本，漏掉它们不影响结果。
_SKIP_TAGS = {"script", "style"}
# 这些标签代表一个块级边界，收尾时断开成独立行
_BLOCK_TAGS = {
    "p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
    "section", "article", "table", "thead", "tbody", "ul", "ol", "blockquote", "pre",
}
# 表格单元格用竖线分隔，保住行列可读性
_CELL_TAGS = {"td", "th"}
_WS_RE = re.compile(r"[ \t 　]+")


class _HtmlTextExtractor(HTMLParser):
    """标准库 HTML 正文抽取器：丢脚本样式、按块级标签断行、表格转竖线。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: List[str] = []
        self._skip_depth = 0

    def _line_start(self) -> bool:
        """当前是否处于行首（尚未写入本行任何文本）。"""
        if not self._parts:
            return True
        tail = "".join(self._parts[-4:])
        return not tail.rsplit("\n", 1)[-1].strip()

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
        elif tag in _BLOCK_TAGS:
            self._parts.append("\n")
        elif tag in _CELL_TAGS and not self._line_start():
            self._parts.append(" | ")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
        elif tag in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self._parts.append(data)

    def text(self) -> str:
        # 实体在 convert_charrefs=True 下已还原；再合并空白，避免缩进撑出空行
        return html.unescape(_WS_RE.sub(" ", "".join(self._parts)))


def parse_html(path: Path) -> List[Dict]:
    """HTML：覆盖「教务系统导出、扩展名叫 .doc 的网页」这一大类。

    正文按块级标签断行后逐行产出，``page`` 记 0。
    """
    extractor = _HtmlTextExtractor()
    extractor.feed(decode_text_bytes(path.read_bytes()))
    return [{"text": line, "page": 0} for line in iter_lines(extractor.text())]


def parse_text(path: Path) -> List[Dict]:
    """纯文本 / Markdown / CSV：按编码链解码后逐行产出。"""
    return [
        {"text": line, "page": 0}
        for line in iter_lines(decode_text_bytes(path.read_bytes()))
    ]


def ole2_unsupported_message(suffix: str) -> str:
    """真 OLE2 二进制 Office 文档的失败提示。

    纯 Python 没有可靠的 Word/PPT 97-2003 正文解析方案，唯一能解的是
    LibreOffice（~400MB 系统依赖，服务器上未必有），代价与收益不成比例。
    因此不解析，但必须把「怎么办」说清楚，而不是沉默跳过。
    """
    kind = {"doc": "Word", "ppt": "PowerPoint"}.get(suffix.lstrip("."), "Office")
    target = {"doc": ".docx", "ppt": ".pptx"}.get(suffix.lstrip("."), "新版格式")
    return (
        f"该文件是 {kind} 97-2003 二进制格式（{suffix}），系统无法直接解析。"
        f"请在 {kind} 中「另存为」{target} 后重新上传。"
    )

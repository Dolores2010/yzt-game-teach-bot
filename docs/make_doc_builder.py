"""竞赛用《应用方案》docx 生成器 —— 排版基础。

只管「怎么写」，不管「写什么」：字体、字号、样式、表格、页眉页脚、页码字段。
内容在 :mod:`make_doc_content`，章节顺序与装配在 :mod:`make_doc`。

中文字体必须同时设置 ``w:ascii`` / ``w:hAnsi`` / ``w:eastAsia`` 三处，
否则 Word 会用默认宋体渲染，页数与观感都不可控。
"""
from __future__ import annotations

import re

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

# ----------------------------- 设计令牌 -----------------------------
# 与项目前端 variables.scss 的主色体系保持一致，方案书里不出现第二个蓝色
PRIMARY = RGBColor(0x40, 0x9E, 0xFF)
TEXT_PRIMARY = RGBColor(0x30, 0x31, 0x33)
TEXT_SECONDARY = RGBColor(0x90, 0x93, 0x99)
DANGER = RGBColor(0xF5, 0x6C, 0x6C)
CHALLENGE = RGBColor(0x7C, 0x3A, 0xED)

FONT_BODY = "Microsoft YaHei"
FONT_MONO = "Consolas"
FONT_ASCII = "Segoe UI"

BODY_SIZE = Pt(10.5)
TABLE_SIZE = Pt(9)


def _set_run_font(run, name: str, size: Pt, bold: bool = False,
                  color: RGBColor | None = None, mono: bool = False) -> None:
    """给 run 设定中西文字体与字号。"""
    run.font.name = FONT_MONO if mono else name
    run.font.size = size
    run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    target = FONT_MONO if mono else name
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attr), target)


def _shade(cell, hex_fill: str) -> None:
    """给表格单元格铺底色。"""
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tc_pr.append(shd)


def _cell_borders(cell, color: str = "DCDFE6", size: int = 4) -> None:
    """给单元格画细边框（Word 默认表格无框线）。"""
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in ("top", "left", "bottom", "right"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(size))
        el.set(qn("w:color"), color)
        borders.append(el)
    tc_pr.append(borders)


def _add_field(paragraph, instr: str) -> None:
    """插入 Word 域代码（PAGE / NUMPAGES），打开文档后刷新为真实值。"""
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr_el = OxmlElement("w:instrText")
    instr_el.set(qn("xml:space"), "preserve")
    instr_el.text = instr
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._element.append(begin)
    run._element.append(instr_el)
    run._element.append(end)


class Doc:
    """封装好的 docx 写作器，所有章节内容通过它的方法落到文档上。"""

    def __init__(self) -> None:
        self.doc = Document()
        self._setup_page()
        self._setup_styles()
        self._setup_footer()

    # ----------------------------- 基础设置 -----------------------------
    def _setup_page(self) -> None:
        section = self.doc.sections[0]
        section.page_width = Cm(21.0)      # A4
        section.page_height = Cm(29.7)
        # 页边距收紧到 2.2cm：20 页硬上限下，每页多出的几行是实打实的容量
        section.top_margin = Cm(2.2)
        section.bottom_margin = Cm(2.0)
        section.left_margin = Cm(2.2)
        section.right_margin = Cm(2.2)

    def _setup_styles(self) -> None:
        normal = self.doc.styles["Normal"]
        normal.font.size = BODY_SIZE
        normal.font.name = FONT_BODY
        rpr = normal.element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            rpr.append(rfonts)
        for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            rfonts.set(qn(attr), FONT_BODY)
        pf = normal.paragraph_format
        pf.line_spacing = 1.32
        pf.space_after = Pt(4)

    def _setup_footer(self) -> None:
        footer = self.doc.sections[0].footer
        para = footer.paragraphs[0]
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = para.add_run("元·智体 应用方案　|　第 ")
        _set_run_font(run, FONT_BODY, Pt(8), color=TEXT_SECONDARY)
        _add_field(para, "PAGE")
        run2 = para.add_run(" 页　共 ")
        _set_run_font(run2, FONT_BODY, Pt(8), color=TEXT_SECONDARY)
        _add_field(para, "NUMPAGES")
        run3 = para.add_run(" 页")
        _set_run_font(run3, FONT_BODY, Pt(8), color=TEXT_SECONDARY)

    def new_section(self) -> None:
        """插入分节符（新页），用于封面 / 目录 / 正文分离。"""
        self.doc.add_section(WD_SECTION.NEW_PAGE)

    # ----------------------------- 文本块 -----------------------------
    def blank(self, count: int = 1) -> None:
        for _ in range(count):
            self.doc.add_paragraph()

    def h1(self, text: str) -> None:
        para = self.doc.add_paragraph()
        para.paragraph_format.space_before = Pt(10)
        para.paragraph_format.space_after = Pt(6)
        para.paragraph_format.keep_with_next = True
        run = para.add_run(text)
        _set_run_font(run, FONT_BODY, Pt(15), bold=True, color=PRIMARY)

    def h2(self, text: str) -> None:
        para = self.doc.add_paragraph()
        para.paragraph_format.space_before = Pt(8)
        para.paragraph_format.space_after = Pt(4)
        para.paragraph_format.keep_with_next = True
        run = para.add_run(text)
        _set_run_font(run, FONT_BODY, Pt(12), bold=True, color=TEXT_PRIMARY)

    def h3(self, text: str) -> None:
        para = self.doc.add_paragraph()
        para.paragraph_format.space_before = Pt(5)
        para.paragraph_format.space_after = Pt(3)
        para.paragraph_format.keep_with_next = True
        run = para.add_run(text)
        _set_run_font(run, FONT_BODY, Pt(10.5), bold=True, color=CHALLENGE)

    def p(self, text: str, indent: bool = True, size: Pt | None = None) -> None:
        """正文段落。支持 ``**加粗**`` 行内标记。"""
        para = self.doc.add_paragraph()
        para.paragraph_format.first_line_indent = Cm(0.74) if indent else Cm(0)
        para.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        self._runs_with_bold(para, text, size or BODY_SIZE)

    def bullet(self, text: str, level: int = 0) -> None:
        para = self.doc.add_paragraph()
        para.paragraph_format.left_indent = Cm(0.74 + level * 0.6)
        para.paragraph_format.first_line_indent = Cm(-0.4)
        para.paragraph_format.space_after = Pt(2)
        marker = "● " if level == 0 else "○ "
        run = para.add_run(marker)
        _set_run_font(run, FONT_BODY, BODY_SIZE, color=PRIMARY)
        self._runs_with_bold(para, text, BODY_SIZE)

    def numbered(self, idx: int, text: str) -> None:
        para = self.doc.add_paragraph()
        para.paragraph_format.left_indent = Cm(0.95)
        para.paragraph_format.first_line_indent = Cm(-0.61)
        para.paragraph_format.space_after = Pt(2)
        run = para.add_run(f"{idx}. ")
        _set_run_font(run, FONT_BODY, BODY_SIZE, bold=True, color=PRIMARY)
        self._runs_with_bold(para, text, BODY_SIZE)

    def _runs_with_bold(self, para, text: str, size: Pt,
                        color: RGBColor | None = None) -> None:
        """把 ``**x**`` 解析成加粗 run、`` `x` `` 解析成等宽 run，其余原样写入。

        方案书正文里大量出现字段名 / 配置项 / API 路径，反引号若原样落盘会
        在 Word 里露出一串 Markdown 记号，因此在这里统一转成等宽小一号字体。
        """
        for i, seg in enumerate(text.split("**")):
            if not seg:
                continue
            for part in re.split(r"(`[^`]+`)", seg):
                if not part:
                    continue
                bold = i % 2 == 1
                if len(part) > 2 and part.startswith("`") and part.endswith("`"):
                    run = para.add_run(part[1:-1])
                    _set_run_font(run, FONT_MONO, Pt(size.pt - 0.5),
                                  bold=bold, color=color, mono=True)
                else:
                    run = para.add_run(part)
                    _set_run_font(run, FONT_BODY, size, bold=bold, color=color)

    def code(self, lines: list[str] | str) -> None:
        """等宽代码/流程块，铺浅灰底以区别于正文。"""
        if isinstance(lines, str):
            lines = lines.split("\n")
        para = self.doc.add_paragraph()
        para.paragraph_format.left_indent = Cm(0.6)
        para.paragraph_format.space_before = Pt(3)
        para.paragraph_format.space_after = Pt(5)
        para.paragraph_format.line_spacing = 1.05
        run = para.add_run("\n".join(lines))
        _set_run_font(run, FONT_MONO, Pt(8.5), color=RGBColor(0x2C, 0x3E, 0x50), mono=True)

    def caption(self, text: str) -> None:
        para = self.doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        para.paragraph_format.space_after = Pt(6)
        self._runs_with_bold(para, text, Pt(8.5), color=TEXT_SECONDARY)

    # ----------------------------- 表格 -----------------------------
    def table(self, headers: list[str], rows: list[list[str]],
              widths: list[float] | None = None) -> None:
        """带表头底色的三线表。``widths`` 为各列厘米宽。"""
        t = self.doc.add_table(rows=1, cols=len(headers))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        for i, head in enumerate(headers):
            cell = t.rows[0].cells[i]
            cell.text = ""
            para = cell.paragraphs[0]
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            para.paragraph_format.space_after = Pt(1)
            run = para.add_run(head)
            _set_run_font(run, FONT_BODY, TABLE_SIZE, bold=True,
                          color=RGBColor(0xFF, 0xFF, 0xFF))
            _shade(cell, "409EFF")
            _cell_borders(cell, "409EFF")
        for r_i, row in enumerate(rows):
            cells = t.add_row().cells
            for c_i, val in enumerate(row):
                cells[c_i].text = ""
                para = cells[c_i].paragraphs[0]
                para.paragraph_format.space_after = Pt(1)
                para.paragraph_format.line_spacing = 1.12
                self._runs_with_bold(para, str(val), TABLE_SIZE)
                _cell_borders(cells[c_i])
                if r_i % 2 == 1:                       # 斑马纹，长表格更易读行
                    _shade(cells[c_i], "F5F7FA")
        if widths:
            for row in t.rows:
                for i, w in enumerate(widths):
                    row.cells[i].width = Cm(w)
        self.blank(1)

    def kv(self, pairs: list[tuple[str, str]], key_w: float = 3.2) -> None:
        """两列参数表（无表头），用于罗列配置项与阈值。"""
        t = self.doc.add_table(rows=0, cols=2)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        for key, val in pairs:
            cells = t.add_row().cells
            cells[0].text = ""
            p0 = cells[0].paragraphs[0]
            p0.paragraph_format.space_after = Pt(1)
            r0 = p0.add_run(key)
            _set_run_font(r0, FONT_BODY, TABLE_SIZE, bold=True, color=PRIMARY)
            _shade(cells[0], "ECF5FF")
            _cell_borders(cells[0])
            cells[1].text = ""
            p1 = cells[1].paragraphs[0]
            p1.paragraph_format.space_after = Pt(1)
            p1.paragraph_format.line_spacing = 1.12
            self._runs_with_bold(p1, val, TABLE_SIZE)
            _cell_borders(cells[1])
            cells[0].width = Cm(key_w)
            cells[1].width = Cm(16.6 - key_w)
        self.blank(1)

    # ----------------------------- 输出 -----------------------------
    def save(self, path) -> None:
        self.doc.save(str(path))

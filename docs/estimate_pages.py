"""估算已生成 docx 的页数（无 LibreOffice 时的替代方案）。

Word 不落盘分页结果，纯 Python 无法精确分页。这里按「正文行容量」估算：
A4 高 29.7cm 减上下页边距 4.2cm = 25.5cm 可用高度，正文 10.5pt / 行距 1.32 时
单行约 0.52cm → 每页约 49 行；表格 9pt / 行距 1.12 单行约 0.42cm。
中文字符按 10.5pt 计约 0.37cm 宽，16.6cm 正文宽约 44 字/行。

估算值用于判断是否超 20 页上限，不作为交付数字。
"""
from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.shared import Pt

BODY_LINE_CM = 0.52          # 正文单行高度（10.5pt × 1.32 行距）
TABLE_LINE_CM = 0.42         # 表格单行高度（9pt × 1.12 行距）
CHARS_PER_LINE = 44          # 正文一行容纳的中文字符数
PAGE_CM = 25.5               # A4 减上下页边距后的可用高度
TABLE_WIDTH_CM = 16.6


def _para_cm(para) -> float:
    """估算一个段落占用的垂直高度（厘米）。"""
    text = para.text.strip()
    if not text:
        return 0.30
    size = para.runs[0].font.size if para.runs and para.runs[0].font.size else Pt(10.5)
    ratio = size.pt / 10.5
    # 换行符与显式行数
    lines = 0
    for chunk in text.split("\n"):
        lines += max(1, -(-len(chunk) // int(CHARS_PER_LINE / ratio)))
    return lines * BODY_LINE_CM * ratio + 0.14


def _table_cm(table) -> float:
    """估算一个表格占用的垂直高度（厘米）。"""
    total = 0.0
    for row in table.rows:
        row_lines = 1
        for cell in row.cells:
            cell_lines = sum(max(1, -(-len(p.text.strip()) // 22)) for p in cell.paragraphs)
            row_lines = max(row_lines, cell_lines)
        total += row_lines * TABLE_LINE_CM + 0.10
    return total + 0.30


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name(
        "元智体-应用方案.docx")
    doc = Document(str(path))

    # 按文档流顺序遍历，段落与表格都要算
    body = doc.element.body
    total_cm = 0.0
    breaks = 0                                     # 分节符（新页）数量
    for child in body.iterchildren():
        tag = child.tag.split("}")[-1]
        if tag == "p":
            from docx.text.paragraph import Paragraph

            para = Paragraph(child, doc)
            total_cm += _para_cm(para)
            if para._element.find(
                    ".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
                    "sectPr") is not None:
                breaks += 1
        elif tag == "tbl":
            from docx.table import Table

            total_cm += _table_cm(Table(child, doc))

    pages = total_cm / PAGE_CM
    # 每个分节符令下一节另起一页，平均浪费半页
    pages += breaks * 0.5

    print(f"文件：{path.name}")
    print(f"段落+表格累计高度：{total_cm:.0f} cm　可用页高：{PAGE_CM} cm")
    print(f"分节符（另起一页）：{breaks} 个")
    print(f"估算页数：约 {pages:.0f} 页　上限 20 页 → "
          f"{'超出，需压缩' if pages > 20 else '在限内'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

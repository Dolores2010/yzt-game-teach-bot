"""组装并生成《元·智体 应用方案》docx。

用法::

    python docs/make_doc.py            # 生成 docs/元智体-应用方案.docx

三个模块的分工：:mod:`make_doc_builder` 管排版，:mod:`make_doc_content` 与
:mod:`make_doc_ai` / :mod:`make_doc_tail` 管内容，本模块只管顺序。
"""
from __future__ import annotations

import sys
from pathlib import Path

# 三个兄弟模块与脚本同目录，直接运行时要先把它加进搜索路径
sys.path.insert(0, str(Path(__file__).resolve().parent))

from make_doc_ai import ch4            # noqa: E402
from make_doc_builder import Doc       # noqa: E402
from make_doc_content import ch1, ch2, ch3, cover, toc   # noqa: E402
from make_doc_tail import ch5, ch6, ch7, closing         # noqa: E402

OUTPUT_NAME = "元智体-应用方案.docx"


def main() -> int:
    """按章节顺序装配文档并保存。"""
    d = Doc()
    cover(d)
    toc(d)
    ch1(d)
    ch2(d)
    ch3(d)
    ch4(d)
    ch5(d)
    ch6(d)
    ch7(d)
    closing(d)

    out = Path(__file__).resolve().parent / OUTPUT_NAME
    d.save(out)
    print(f"已生成：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

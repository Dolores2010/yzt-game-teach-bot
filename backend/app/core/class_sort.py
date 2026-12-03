"""班级名排序工具。

班级名通常形如「软件 2301 班」「2024级智能体开发二班」，直接按字符串比较会得到
「10 班 < 2 班」的错序。这里把名字拆成「文字段 / 数字段」并让数字按数值比较，
得到符合人眼习惯的自然序。
"""
from __future__ import annotations

import re

_DIGITS_RE = re.compile(r"(\d+)")


def class_sort_key(name: str | None) -> tuple:
    """生成自然排序键：数字段按数值、文字段按字面。

    ``软件2班`` < ``软件10班``；中文按 Unicode 码位稳定排序（不依赖服务器 locale）。
    """
    parts: list[tuple[int, int | str]] = []
    for piece in _DIGITS_RE.split((name or "").strip()):
        if not piece:
            continue
        parts.append((0, int(piece)) if piece.isdigit() else (1, piece))
    # 空名字排最前，保证排序键长度一致时也不会抛异常
    return tuple(parts)


def sort_classes(classes) -> list:
    """按班级名自然序排序（同名时用 classId 兜底，保证顺序稳定）。"""
    return sorted(classes, key=lambda c: (class_sort_key(c.className), c.classId))

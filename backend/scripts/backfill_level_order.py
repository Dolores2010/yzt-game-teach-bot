"""把存量关卡的 ``order`` 回填为连续序号（1..N），幂等。

背景：早期数据里基础关卡 ``order`` 全为 0，前端排序靠 ``ORDER BY order``
实际上退化成了行扫描顺序——题目一增删就可能变。本脚本按
「先 type（basic 在前）、再 id」的天然顺序改写 ``order``，让排序有明确依据。

* 只改 ``order``，不动 id、状态、题目内容。
* 已正确编号的学期跳过，可反复执行。
* ``--dry-run`` 只打印计划，不写库。
* ``--term`` 指定学期；缺省处理全部学期（各自独立编号）。

用法（backend 目录）：
    .venv/bin/python -m scripts.backfill_level_order --dry-run
    .venv/bin/python -m scripts.backfill_level_order
"""
from __future__ import annotations

import sys

from sqlalchemy import select

from app.db.models.level import Level
from app.db.session import init_db, session_scope


def backfill(term_id: str | None = None, dry_run: bool = False) -> dict:
    """按 (type, id) 顺序为每个学期的基础关卡与隐藏题重排 order。"""
    init_db()
    stats = {"terms": 0, "updated": 0, "skipped": []}
    with session_scope() as session:
        stmt = select(Level.termId).distinct()
        if term_id:
            stmt = stmt.where(Level.termId == term_id)
        term_ids = [t for t in session.execute(stmt).scalars().all() if t]

        for tid in sorted(term_ids):
            levels = session.execute(
                select(Level).where(Level.termId == tid).order_by(Level.type, Level.id)
            ).scalars().all()
            if not levels:
                continue
            stats["terms"] += 1

            # 基础关卡先编号（1..n），隐藏题接在后面（n+1..），两段各自连续
            changed = 0
            for idx, lv in enumerate(levels, start=1):
                if lv.order != idx:
                    changed += 1
                    if not dry_run:
                        lv.order = idx
            if changed == 0:
                stats["skipped"].append(tid)
            else:
                stats["updated"] += changed
                if dry_run:
                    print(f"  [dry-run] 学期 {tid}：{len(levels)} 个关卡需重排")
                else:
                    print(f"  学期 {tid}：已重排 {len(levels)} 个关卡")
        if not dry_run:
            session.flush()
    return stats


def main() -> int:
    args = sys.argv[1:]
    dry_run = "--dry-run" in args
    term_id = None
    if "--term" in args:
        idx = args.index("--term")
        if idx + 1 < len(args):
            term_id = args[idx + 1]

    print("回填关卡 order ...")
    stats = backfill(term_id=term_id, dry_run=dry_run)
    if stats["skipped"]:
        print(f"  已编号、无需改动：{', '.join(stats['skipped'])}")
    print(f"  共处理 {stats['terms']} 个学期，"
          f"{'待' if dry_run else '已'}更新 {stats['updated']} 条记录")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

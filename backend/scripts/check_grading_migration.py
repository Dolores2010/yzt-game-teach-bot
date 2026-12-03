"""迁移自检：在数据库副本上跑两次 init_db，确认新列补齐且幂等。"""
import os
import sqlite3

from sqlalchemy import inspect

from app.db.session import engine, init_db

init_db()
init_db()  # 跑两次验证幂等

cols = {c["name"] for c in inspect(engine).get_columns("code_submissions")}
for name in ("ai_score", "ai_confidence", "ai_action", "ai_comment",
             "ai_trace", "ai_graded_at", "graded_by"):
    print(("OK  " if name in cols else "MISS"), name)

path = os.path.join(os.environ["YZT_DATA_DIR"], "yzt.db")
conn = sqlite3.connect(path)
total = conn.execute("select count(*) from code_submissions").fetchone()[0]
dirty = conn.execute(
    "select count(*) from code_submissions where ai_action is not null"
).fetchone()[0]
print("存量提交行数:", total)
print("ai_action 非空（应为 0，表示未回填）:", dirty)

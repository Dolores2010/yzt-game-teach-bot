"""SQLAlchemy 引擎、会话工厂、建表入口。

SQLite 同步驱动；会话通过 ``get_session()`` 工厂创建。
``init_db()`` 在应用启动时建表（幂等），seed 由 ``app.db.seed`` 单独调用。

原基于裸 SQL 的数据操作已迁移至 ORM：通用 qa/plaza 见 ``app.services.store``，
课程资料见 ``app.db.material_store``，查重/作业文件见 ``app.db.plagiarism_store``
与 ``app.db.assignment_store``。
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

logger = logging.getLogger("yzt")

# SQLite 连接：启用外键约束，行工厂由 SQLAlchemy 层处理。
# 连接池大小、锁等待时间均可在 .env 调整，以适配不同规模的并发课堂。
engine: Engine = create_engine(
    f"sqlite:///{settings.SQLITE_PATH}",
    echo=False,
    future=True,
    connect_args={
        "check_same_thread": False,  # FastAPI 多线程访问 SQLite
        # DBAPI 层等待时长与 busy_timeout 对齐（秒）
        "timeout": max(1, settings.SQLITE_BUSY_TIMEOUT_MS // 1000),
    },
    pool_size=max(1, settings.DB_POOL_SIZE),
    max_overflow=max(0, settings.DB_MAX_OVERFLOW),
    pool_timeout=max(1, settings.DB_POOL_TIMEOUT),
    # 高并发下优先复用最近释放的连接，减少反复建连的开销
    pool_use_lifo=True,
)


@event.listens_for(engine, "connect")
def _apply_sqlite_pragmas(dbapi_conn, _record):  # noqa: ANN001
    """每次建立连接时应用 SQLite 运行参数。

    - ``foreign_keys``：SQLite 默认不开启外键，需显式启用。
    - ``journal_mode=WAL``：默认的 DELETE 日志模式下写事务会阻塞所有读，
      长耗时任务（如查重）写库期间整站接口都会被拖死；WAL 下读写互不阻塞。
      该设置写入数据库文件头并持久生效，重复执行幂等。
    - ``busy_timeout``：锁等待由配置控制（默认 30s），吸收全班同时提交的瞬时争抢。
    - ``synchronous=NORMAL``：WAL 下的推荐取值，减少 fsync 次数。
    - ``cache_size`` / ``temp_store``：把热点页与临时排序放在内存，降低看板聚合抖动。
    """
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute(f"PRAGMA busy_timeout={max(1000, settings.SQLITE_BUSY_TIMEOUT_MS)}")
    cur.execute("PRAGMA synchronous=NORMAL")
    cur.execute(f"PRAGMA cache_size=-{max(8, settings.SQLITE_CACHE_MB) * 1024}")
    cur.execute("PRAGMA temp_store=MEMORY")
    cur.execute("PRAGMA wal_autocheckpoint=1000")
    cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def _migrate_legacy_plagiarism_tasks() -> None:
    """Upgrade the first-version plagiarism task table to the current ORM schema.

    ``create_all`` intentionally does not alter an existing table. Early project
    versions used camelCase columns and a string primary key, while the current
    implementation uses an integer row id plus ``task_id``. Rebuild the table
    once and preserve the fields that have direct equivalents.
    """
    inspector = inspect(engine)
    if not inspector.has_table("plagiarism_tasks"):
        return
    columns = {column["name"] for column in inspector.get_columns("plagiarism_tasks")}
    if "task_id" in columns or not {"id", "levelId", "levelLabel", "status", "createdAt"} <= columns:
        return

    from app.db.base import Base

    legacy_table = "plagiarism_tasks_legacy"
    with engine.begin() as connection:
        connection.execute(text(f'DROP TABLE IF EXISTS "{legacy_table}"'))
        connection.execute(
            text(f'ALTER TABLE plagiarism_tasks RENAME TO "{legacy_table}"')
        )
        Base.metadata.tables["plagiarism_tasks"].create(bind=connection)
        connection.execute(
            text(
                f"""
                INSERT INTO plagiarism_tasks (
                    task_id, assignment_id, assignment_name, status,
                    total_pairs, high_risk_count, medium_risk_count, low_risk_count,
                    threshold, code_weight, report_weight, code_threshold,
                    report_threshold, created_at
                )
                SELECT
                    id, "levelId", "levelLabel", status,
                    0, 0, 0, 0,
                    0.7, 0.4, 0.6, 0.75,
                    0.75, CAST("createdAt" AS TEXT)
                FROM "{legacy_table}"
                """
            )
        )
        connection.execute(text(f'DROP TABLE "{legacy_table}"'))
    logger.info("旧版 plagiarism_tasks 表已升级并保留历史任务")


#: 需要绑定学期的业务表：表名 -> 默认学期外键列名（均为 TEXT 的 term_id）
_TERM_SCOPED_TABLES: dict[str, str] = {
    "material_folders": "term_id",
    "material_files": "term_id",
    "course_files": "term_id",
    "course_materials": "term_id",
    "assignment_folders": "term_id",
    "assignment_files": "term_id",
    "plagiarism_tasks": "term_id",
    "levels": "term_id",
    "level_progress": "termId",
    "code_submissions": "term_id",
    "user_badges": "term_id",
    "qa_records": "term_id",
    "plaza_questions": "term_id",
    "team_members": "term_id",
    "classes": "term_id",
}


def _migrate_add_term_columns() -> None:
    """为存量表补 ``term_id`` 列并回填默认学期。

    项目未引入 Alembic，沿用 :func:`_migrate_legacy_plagiarism_tasks` 的轻量做法：
    ``create_all`` 不会改动已存在的表，故此处显式 ``ALTER TABLE ADD COLUMN``，
    再把历史数据回填到默认学期（``2025-2026-2``），最后补索引。
    """
    inspector = inspect(engine)
    from app.db.term_store import DEFAULT_TERM_ID

    with engine.begin() as connection:
        for table, column in _TERM_SCOPED_TABLES.items():
            if not inspector.has_table(table):
                continue
            columns = {c["name"] for c in inspector.get_columns(table)}
            if column in columns:
                continue
            connection.execute(
                text(f'ALTER TABLE "{table}" ADD COLUMN "{column}" VARCHAR(32)')
            )
            connection.execute(
                text(f'UPDATE "{table}" SET "{column}" = :term WHERE "{column}" IS NULL'),
                {"term": DEFAULT_TERM_ID},
            )
            connection.execute(
                text(f'CREATE INDEX IF NOT EXISTS "ix_{table}_{column}" ON "{table}" ("{column}")')
            )
            logger.info("表 %s 已新增学期列 %s 并回填 %s", table, column, DEFAULT_TERM_ID)

    _migrate_level_progress_term_unique()
    _migrate_user_badge_term_unique()
    _migrate_team_member_term_pk()


#: ``code_submissions`` 的批阅智能体字段：列名 -> SQLite 类型。
#: 与 :class:`app.db.models.grading.CodeSubmission` 的 ai* 映射一一对应。
_GRADING_AI_COLUMNS: dict[str, str] = {
    "ai_score": "INTEGER",
    "ai_confidence": "FLOAT",
    "ai_action": "VARCHAR(16)",
    "ai_comment": "TEXT",
    "ai_trace": "TEXT",
    "ai_graded_at": "DATETIME",
    "graded_by": "VARCHAR(16)",
}


def _migrate_add_grading_ai_columns() -> None:
    """为存量 ``code_submissions`` 表补齐批阅智能体字段。

    同 :func:`_migrate_add_term_columns` 的轻量做法（项目未引入 Alembic）：
    ``create_all`` 不改动已存在的表，故显式 ``ALTER TABLE ADD COLUMN``。

    **不回填任何默认值**：留 NULL 即表示「该提交未经智能体批阅」，与
    「智能体批阅后判定为 needs_review」是两种不同状态，不可混同。
    """
    inspector = inspect(engine)
    if not inspector.has_table("code_submissions"):
        return
    existing = {c["name"] for c in inspector.get_columns("code_submissions")}
    missing = {name: sql_type for name, sql_type in _GRADING_AI_COLUMNS.items()
               if name not in existing}
    if not missing:
        return
    with engine.begin() as connection:
        for name, sql_type in missing.items():
            connection.execute(
                text(f'ALTER TABLE "code_submissions" ADD COLUMN "{name}" {sql_type}')
            )
    logger.info("表 code_submissions 已新增批阅智能体字段：%s", "、".join(missing))


def _rebuild_table(table: str, columns: list[str]) -> None:
    """按「改名 → 依模型建新表 → 拷数据 → 删旧表」重建单张表。

    SQLite 无法直接修改主键/唯一约束，学期维度加入联合键时只能重建。
    ``columns`` 为新旧表共有、需要迁移的列（不含自增主键）。

    注意：SQLite 重命名表时索引会跟随旧表保留同名，若不先删除，
    新表按模型建索引会撞名，故重建前显式清理旧表索引。
    """
    from app.db.base import Base

    legacy = f"{table}_rebuild"
    column_sql = ", ".join(f'"{c}"' for c in columns)
    with engine.begin() as connection:
        connection.execute(text(f'DROP TABLE IF EXISTS "{legacy}"'))
        connection.execute(text(f'ALTER TABLE "{table}" RENAME TO "{legacy}"'))
        stale_indexes = connection.execute(
            text(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'index' AND tbl_name = :t AND sql IS NOT NULL"
            ),
            {"t": legacy},
        ).scalars().all()
        for index_name in stale_indexes:
            connection.execute(text(f'DROP INDEX IF EXISTS "{index_name}"'))
        Base.metadata.tables[table].create(bind=connection)
        connection.execute(
            text(f'INSERT INTO "{table}" ({column_sql}) SELECT {column_sql} FROM "{legacy}"')
        )
        connection.execute(text(f'DROP TABLE "{legacy}"'))
    logger.info("表 %s 已重建以纳入学期维度", table)


def _has_constraint(table: str, name: str) -> bool:
    """表上是否已存在指定名称的唯一约束或索引。"""
    inspector = inspect(engine)
    names = {c["name"] for c in inspector.get_unique_constraints(table)}
    names |= {i["name"] for i in inspector.get_indexes(table)}
    return name in names


def _migrate_level_progress_term_unique() -> None:
    """``level_progress`` 唯一键 ``(userId, levelId)`` → ``(userId, levelId, termId)``。"""
    inspector = inspect(engine)
    if not inspector.has_table("level_progress"):
        return
    if _has_constraint("level_progress", "uq_user_level_term"):
        return
    if not _has_constraint("level_progress", "uq_user_level"):
        return
    _rebuild_table(
        "level_progress",
        ["userId", "levelId", "termId", "status", "score", "maxScore", "attempts", "completedAt"],
    )


def _migrate_user_badge_term_unique() -> None:
    """``user_badges`` 唯一键 ``(userId, badgeId)`` → ``(userId, badgeId, termId)``。"""
    inspector = inspect(engine)
    if not inspector.has_table("user_badges"):
        return
    if _has_constraint("user_badges", "uq_user_badge_term"):
        return
    if not _has_constraint("user_badges", "uq_user_badge"):
        return
    _rebuild_table("user_badges", ["userId", "badgeId", "term_id", "unlockedAt"])


def _migrate_team_member_term_pk() -> None:
    """``team_members`` 主键由 ``userId`` 改为自增 ``id``，并联合唯一 ``(userId, term_id)``。

    同一教师可在多个学年任教，原来的单列主键无法表达。
    """
    inspector = inspect(engine)
    if not inspector.has_table("team_members"):
        return
    columns = {c["name"] for c in inspector.get_columns("team_members")}
    if "id" in columns:
        return
    _rebuild_table(
        "team_members",
        ["userId", "realName", "username", "role", "email", "classIds",
         "classNames", "studentCount", "status", "term_id"],
    )


def get_session() -> Session:
    """创建一个新的 DB 会话（调用方负责关闭，推荐用 ``session_scope``）。"""
    return SessionLocal()


@contextmanager
def session_scope() -> Iterator[Session]:
    """事务作用域：自动提交/回滚/关闭。"""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db() -> None:
    """建表（幂等）。应用启动时由 lifespan 调用。"""
    from app.db import models  # noqa: F401  导入以注册模型到 metadata
    from app.db.base import Base

    settings.ensure_dirs()
    _migrate_legacy_plagiarism_tasks()
    Base.metadata.create_all(bind=engine)
    _migrate_add_term_columns()
    _migrate_add_grading_ai_columns()
    logger.info("数据库表已就绪：%s", settings.SQLITE_PATH)

"""Interactive, one-time creation of the first leader and active term."""
from __future__ import annotations

import getpass
import re
import sys
from datetime import datetime
from uuid import uuid4

from sqlalchemy import func, select

from app.core.security import hash_password
from app.db.models.course import TeamMember
from app.db.models.term import Term
from app.db.models.user import User
from app.db.session import init_db, session_scope


def bootstrap(username: str, real_name: str, password: str,
              academic_year: str) -> None:
    """Create both records atomically; refuse databases already in use."""
    match = re.fullmatch(r"(\d{4})-(\d{4})", academic_year)
    if not match or int(match.group(2)) != int(match.group(1)) + 1:
        raise ValueError("学年格式应为 2026-2027，且结束年份比开始年份大 1")
    if not username.strip() or not real_name.strip():
        raise ValueError("账号和姓名不能为空")
    if len(password.encode("utf-8")) < 8 or len(password.encode("utf-8")) > 72:
        raise ValueError("密码长度须为 8 至 72 字节")

    init_db()
    with session_scope() as session:
        if session.scalar(select(func.count()).select_from(User)) or session.scalar(
            select(func.count()).select_from(Term)
        ):
            raise ValueError("数据库已有账号或学期，不能重复初始化")
        term_id = f"{academic_year}-2"
        user_id = f"leader-{uuid4().hex[:12]}"
        session.add(Term(
            term_id=term_id, academic_year=academic_year, semester=2,
            name=f"{academic_year}学年 第二学期", is_current=1,
            status="active", created_at=datetime.now().isoformat(timespec="seconds"),
        ))
        session.add(User(
            id=user_id, username=username.strip(), realName=real_name.strip(),
            role="leader", passwordHash=hash_password(password), status="active",
        ))
        session.add(TeamMember(
            userId=user_id, realName=real_name.strip(), username=username.strip(),
            role="leader", classIds=[], classNames=[], studentCount=0,
            status="active", termId=term_id,
        ))


def main() -> int:
    print("首次初始化：创建课程组长和当前学期")
    username = input("组长登录账号：").strip()
    real_name = input("组长姓名：").strip()
    academic_year = input("当前学年（例如 2026-2027）：").strip()
    password = getpass.getpass("登录密码：")
    confirmation = getpass.getpass("再次输入密码：")
    if password != confirmation:
        print("两次密码不一致", file=sys.stderr)
        return 1
    try:
        bootstrap(username, real_name, password, academic_year)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print("初始化完成。请使用组长账号登录。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

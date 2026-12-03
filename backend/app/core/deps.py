"""FastAPI 依赖：DB 会话、当前登录用户、当前学期。

路由通过 ``Depends(get_db)`` 取会话、``Depends(get_current_user)`` 取当前用户、
``Depends(get_term_id)`` 取本次请求作用的学期。
"""
from __future__ import annotations

from typing import Iterator

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.models.user import User
from app.db.session import SessionLocal
from app.models.schemas import APIResponse


def get_db() -> Iterator[Session]:
    """提供 DB 会话，请求正常结束自动提交，异常回滚。"""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    else:
        db.commit()
    finally:
        db.close()


def get_current_user(
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
) -> User | None:
    """从 Authorization 头解析 JWT 还原当前用户。

    未登录或 token 无效返回 None（路由自行决定是否拒绝）。
    """
    if not authorization:
        return None
    token = authorization.replace("Bearer ", "").strip()
    if not token:
        return None
    payload = decode_access_token(token)
    if not payload:
        return None
    user_id = payload.get("sub")
    if not user_id:
        return None
    user = db.get(User, user_id)
    # 停用账号的旧 token 可能在 7 天有效期内继续被使用；每次取用户时校验状态，
    # 使「停用」能立即生效，而不是等 token 自然过期。
    if user is None or user.status != "active":
        return None
    return user


def require_user(user: User | None = Depends(get_current_user)) -> User:
    """强制要求登录，未登录抛 401（由全局异常处理转统一格式）。"""
    if user is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail="未登录或登录已过期")
    return user


def get_term_id(
    x_term_id: str = Header(default="", alias="X-Term-Id"),
    db: Session = Depends(get_db),
) -> str:
    """解析本次请求作用的学期。

    请求头 ``X-Term-Id`` 为空时回落到系统当前学期；显式传入无效学期抛 400。
    """
    from app.db.term_store import resolve_term_id

    resolved = resolve_term_id(db, x_term_id.strip() or None)
    if resolved is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=400, detail="学期不存在或未初始化")
    return resolved


def term_write_guard(db: Session, term_id: str) -> APIResponse | None:
    """写操作的学期守卫：归档学期只读。

    可写返回 ``None``；不可写返回 ``code=4003`` 的失败响应，供路由直接 return。
    """
    from app.db.term_store import is_term_writable

    if is_term_writable(db, term_id):
        return None
    return APIResponse.fail("当前为归档学期，数据只读，请切换到进行中的学期后操作", code=4003)

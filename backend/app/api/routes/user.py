"""用户认证与角色管理 —— API 路由。

真实 users 表 + bcrypt 密码校验 + JWT 无状态 token。
所有接口统一返回 ``{"code", "data", "msg"}``。
"""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, decode_access_token, verify_password
from app.db.models.user import User
from app.core.deps import get_db
from app.models.schemas import APIResponse

router = APIRouter()


@router.post("/api/user/login", summary="登录")
def login(username: str = Body(..., embed=True), password: str = Body(..., embed=True),
          db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if not user or not verify_password(password, user.passwordHash):
        return APIResponse.fail("用户名或密码错误", code=4001)
    if user.status != "active":
        return APIResponse.fail("账号已停用", code=4001)
    token = create_access_token(user.id, user.role)
    return APIResponse.ok({"token": token, "user": user.to_dict()})


@router.post("/api/user/logout", summary="登出")
def logout():
    # JWT 无状态：前端丢弃 token 即登出，后端无需处理
    return APIResponse.ok(msg="登出成功")


@router.get("/api/user/info", summary="获取当前用户信息")
def get_user_info(authorization: str = Header(default=""), db: Session = Depends(get_db)):
    token = authorization.replace("Bearer ", "").strip()
    payload = decode_access_token(token)
    if not payload:
        return APIResponse.fail("未登录或登录已过期", code=4010)
    user = db.get(User, payload.get("sub"))
    if not user:
        return APIResponse.fail("用户不存在", code=4010)
    return APIResponse.ok(user.to_dict())

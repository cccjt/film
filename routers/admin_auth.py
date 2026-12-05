"""登录接口：密码决定角色（admin / user），退出，当前登录态。

登录只需密码；同一 IP 连续错 3 次锁定（1 分钟 -> 30 分钟 -> 24 小时逐级升级）。
路径沿用 /api/admin/auth/*（历史原因），实际对两种角色通用。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from protocol import MovieException, ok
from schemas import LoginParams
from security import (
    COOKIE_NAME,
    ROLE_ADMIN,
    client_ip,
    create_session,
    delete_session,
    detect_role,
    extract_token,
    humanize_seconds,
    lock_remaining,
    record_failure,
    record_success,
    require_login,
)

router = APIRouter(prefix="/api/admin/auth", tags=["auth"])


@router.post("/login")
def login(params: LoginParams, request: Request, response: Response, db: Session = Depends(get_db)):
    """密码登录，下发 HttpOnly 会话 cookie；按 IP 升级锁定。"""
    ip = client_ip(request)

    # 锁定期内直接拒绝，不做密码校验
    remaining = lock_remaining(db, ip)
    if remaining > 0:
        raise MovieException(
            f"密码错误次数过多，IP 已锁定，请 {humanize_seconds(remaining)} 后重试",
            code=429,
            status_code=429,
            data={"locked": True, "retryAfterSeconds": remaining},
        )

    role = detect_role(params.password)
    if role is None:
        result = record_failure(db, ip)
        if result["locked"]:
            seconds = result["retryAfterSeconds"]
            raise MovieException(
                f"密码错误次数过多，IP 已锁定，请 {humanize_seconds(seconds)} 后重试",
                code=429,
                status_code=429,
                data={"locked": True, "retryAfterSeconds": seconds},
            )
        raise MovieException(
            f"密码错误，还可尝试 {result['remainingAttempts']} 次",
            code=401,
            status_code=401,
            data={"remainingAttempts": result["remainingAttempts"]},
        )

    record_success(db, ip)
    token = create_session(db, role)
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.session_days * 24 * 3600,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return ok({"role": role, "admin": role == ROLE_ADMIN}, "登录成功")


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    """退出登录：删除服务端会话并清除 cookie。"""
    token = extract_token(request)
    if token:
        delete_session(db, token)
    response.delete_cookie(COOKIE_NAME, path="/")
    return ok(None, "已退出登录")


@router.get("/me")
def me(request: Request, db: Session = Depends(get_db)):
    """当前登录态：角色 + 是否管理员（未登录 401）。"""
    role = require_login(request, db)
    return ok({"role": role, "admin": role == ROLE_ADMIN})

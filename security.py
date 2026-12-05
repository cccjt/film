"""鉴权：双角色密码登录 + 按 IP 的升级锁定。

口径（需求方 2026-10-18 定）：
- 登录只需密码（无用户名），密码决定角色：
  ADMIN_PASSWORD -> admin（进电影站 + 顶部「后台管理」入口）
  USER_PASSWORD  -> user （只进电影站）
- 同一 IP 连续输错 3 次触发锁定，惩罚逐级升级：
  第 1 次锁 1 分钟、第 2 次锁 30 分钟、第 3 次起锁 24 小时；
- 锁定期内直接拒绝（HTTP 429 + 剩余秒数），不做密码校验；
- 登录成功即清零该 IP 的失败计数与锁定级别。

会话角色复用 admin_session.username 列存放（值是 'admin' / 'user'），
避免为加角色再改表结构——线上库已有该表，加列需要手工迁移。
"""
from __future__ import annotations

import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from models import AdminSession, LoginAttempt
from protocol import MovieException

COOKIE_NAME = "session"

ROLE_ADMIN = "admin"
ROLE_USER = "user"
ROLE_GUEST = "guest"  # 仅 AUTH_DISABLED=true 时出现，表示免登录游客

# 连续失败次数上限与各级锁定时长（秒）
MAX_ATTEMPTS = 3
LOCK_SECONDS = (60, 1800, 86400)  # 1 分钟 / 30 分钟 / 24 小时


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def client_ip(request: Request) -> str:
    """取客户端 IP：优先 X-Forwarded-For 首段，其次 X-Real-IP，最后直连地址。

    ⚠️ 反向代理部署时靠这两个头识别真实 IP；若服务直接裸露在公网，
    攻击者可伪造这两个头绕过锁定——那种部署方式应改只用 request.client.host。
    """
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded.strip():
        return forwarded.split(",")[0].strip()[:64]
    real = request.headers.get("X-Real-IP", "")
    if real.strip():
        return real.strip()[:64]
    return (request.client.host if request.client else "unknown")[:64]


def humanize_seconds(seconds: int) -> str:
    """秒数转中文时长（锁定提示用）。"""
    if seconds >= 3600:
        return f"{seconds // 3600} 小时"
    if seconds >= 60:
        return f"{seconds // 60} 分钟"
    return f"{seconds} 秒"


def detect_role(password: str) -> str | None:
    """密码 -> 角色；空密码或都不匹配返回 None（常量时间比较，防时序侧信道）。

    先比管理员密码：两者配置成同一个值时以管理员为准（避免管理员被降级）。
    """
    password = password or ""
    if not password:
        return None
    if settings.admin_password and hmac.compare_digest(settings.admin_password, password):
        return ROLE_ADMIN
    if settings.user_password and hmac.compare_digest(settings.user_password, password):
        return ROLE_USER
    return None


# ===== 登录锁定 =====

def lock_remaining(db: Session, ip: str) -> int:
    """返回锁定剩余秒数；未锁定或已到期返回 0（到期顺带清除锁定标记）。"""
    row = db.get(LoginAttempt, ip)
    if row is None or row.locked_until is None:
        return 0
    remaining = (row.locked_until - _now()).total_seconds()
    if remaining <= 0:
        row.locked_until = None
        row.fail_count = 0
        row.updated_at = _now()
        db.commit()
        return 0
    return int(remaining) + 1


def record_failure(db: Session, ip: str) -> dict:
    """记录一次密码失败；满 3 次按当前级别锁定并清零本轮计数。

    返回 {"locked": bool, "retryAfterSeconds": int, "remainingAttempts": int}。
    """
    row = db.get(LoginAttempt, ip)
    if row is None:
        row = LoginAttempt(ip=ip, fail_count=0, strike=0, updated_at=_now())
        db.add(row)
    row.fail_count += 1
    row.updated_at = _now()
    if row.fail_count >= MAX_ATTEMPTS:
        # strike=0 -> 1 分钟；1 -> 30 分钟；>=2 -> 24 小时（封顶）
        seconds = LOCK_SECONDS[min(row.strike, len(LOCK_SECONDS) - 1)]
        row.strike += 1
        row.locked_until = _now() + timedelta(seconds=seconds)
        row.fail_count = 0
        db.commit()
        return {"locked": True, "retryAfterSeconds": seconds, "remainingAttempts": 0}
    db.commit()
    return {"locked": False, "retryAfterSeconds": 0, "remainingAttempts": MAX_ATTEMPTS - row.fail_count}


def record_success(db: Session, ip: str) -> None:
    """登录成功：清零失败计数与锁定级别。"""
    row = db.get(LoginAttempt, ip)
    if row is None:
        return
    row.fail_count = 0
    row.strike = 0
    row.locked_until = None
    row.updated_at = _now()
    db.commit()


# ===== 会话 =====

def create_session(db: Session, role: str) -> str:
    """签发会话 token（默认 7 天有效）；角色写入 username 列。"""
    token = secrets.token_hex(32)
    db.add(
        AdminSession(
            token=token,
            username=role,
            created_at=_now(),
            expires_at=_now() + timedelta(days=settings.session_days),
        )
    )
    db.commit()
    return token


def delete_session(db: Session, token: str) -> None:
    db.execute(delete(AdminSession).where(AdminSession.token == token))
    db.commit()


def resolve_role(db: Session, token: str | None) -> str | None:
    """解析 token 对应角色；过期会话顺手清理。"""
    if not token:
        return None
    row = db.get(AdminSession, token)
    if row is None:
        return None
    if row.expires_at is not None and row.expires_at < _now():
        db.delete(row)
        db.commit()
        return None
    role = (row.username or "").strip()
    # 老会话只存了 'admin'（单密码时代），按管理员处理；未知值一律视为普通用户
    if role == ROLE_ADMIN:
        return ROLE_ADMIN
    if role == ROLE_USER:
        return ROLE_USER
    return ROLE_USER if role else None


def purge_expired(db: Session) -> None:
    """清理过期会话。"""
    db.execute(delete(AdminSession).where(AdminSession.expires_at < _now()))
    db.commit()


def extract_token(request: Request) -> str | None:
    """从 cookie 或 Authorization 头取 token。"""
    token = request.cookies.get(COOKIE_NAME)
    if token:
        return token
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        return header[7:].strip()
    return None


def require_login(request: Request, db: Session) -> str:
    """校验登录态（任意角色），未登录抛 401。"""
    role = resolve_role(db, extract_token(request))
    if role is None:
        raise MovieException("登录已过期，请重新登录", code=401, status_code=401)
    return role


def require_admin(request: Request, db: Session) -> str:
    """校验管理员权限：未登录 401，普通用户 403。"""
    role = require_login(request, db)
    if role != ROLE_ADMIN:
        raise MovieException("需要管理员权限", code=403, status_code=403)
    return role


def app_key_valid(request: Request) -> bool:
    """校验安卓 TV 端只读密钥（X-App-Key）；未配置密钥时一律不通过。"""
    expected = settings.app_access_key
    if not expected:
        return False
    supplied = request.headers.get("X-App-Key", "")
    return bool(supplied) and hmac.compare_digest(expected, supplied)


def current_role(request: Request, db: Session = Depends(get_db)) -> str:
    """FastAPI 依赖：取当前登录角色（未登录 401）。"""
    return require_login(request, db)


def current_read_access(request: Request, db: Session = Depends(get_db)) -> str:
    """FastAPI 依赖：只读数据放行，登录会话或 TV 端密钥任一满足即可。

    仅用于公开读接口（列表/详情/分类/统计）；后台写接口仍走 require_admin。
    AUTH_DISABLED=true 时游客也放行（本地截图/演示用），返回 ROLE_GUEST。
    """
    role = resolve_role(db, extract_token(request))
    if role is not None:
        return role
    if settings.auth_disabled:
        return ROLE_GUEST
    if app_key_valid(request):
        return "app"
    raise MovieException("登录已过期，请重新登录", code=401, status_code=401)

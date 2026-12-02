"""密码、数据库会话和业务请求权限。"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timezone
from typing import Literal

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel

from app.db.connection import get_connection

COOKIE_NAME = "stock_session"
USERNAME_PATTERN = r"^[A-Za-z0-9_.-]{3,64}$"


class User(BaseModel):
    id: int
    username: str
    role: Literal["reader", "operator"]


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def validate_username(username: str) -> str:
    if not re.fullmatch(USERNAME_PATTERN, username):
        raise ValueError("用户名须为 3–64 位字母、数字、下划线、短横线或点")
    return username


def hash_password(password: str) -> str:
    if not 8 <= len(password) <= 20:
        raise ValueError("密码长度须为 8–20 位")
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
    return f"scrypt${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, salt, expected = stored.split("$")
        if algorithm != "scrypt":
            return False
        digest = hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError):
        return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def csrf_token(token: str) -> str:
    return hmac.new(token.encode(), b"stock-csrf", hashlib.sha256).hexdigest()


def current_user(request: Request) -> User:
    token = request.cookies.get(COOKIE_NAME, "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise HTTPException(status_code=401, detail="请先登录")
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT u.id, u.username, u.role FROM user_session s
                   JOIN user_account u ON u.id = s.user_id
                   WHERE s.token_hash = %s AND s.expires_at > %s AND u.enabled = 1""",
                (token_hash(token), utcnow()),
            )
            row = cursor.fetchone()
    finally:
        conn.close()
    if row is None:
        raise HTTPException(status_code=401, detail="登录已过期，请重新登录")
    return User(**row)


def require_csrf(request: Request) -> None:
    token = request.cookies.get(COOKIE_NAME, "")
    supplied = request.headers.get("X-CSRF-Token", "")
    if not token or not re.fullmatch(r"[0-9a-f]{64}", supplied) or not hmac.compare_digest(supplied, csrf_token(token)):
        raise HTTPException(status_code=403, detail="请求校验失败，请刷新页面")


def authorize_business(request: Request, user: User = Depends(current_user)) -> User:
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        if user.role != "operator":
            raise HTTPException(status_code=403, detail="只读用户无操作权限")
        require_csrf(request)
    return user

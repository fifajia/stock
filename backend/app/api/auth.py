"""平台登录、会话查询及退出。"""
from datetime import timedelta
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.core.auth import (
    COOKIE_NAME, USERNAME_PATTERN, User, csrf_token, current_user, hash_password,
    require_csrf, token_hash, utcnow, verify_password,
)
from app.core.config import settings
from app.db.connection import get_connection

router = APIRouter(prefix="/api/auth", tags=["auth"])
DUMMY_HASH = hash_password(secrets.token_urlsafe(15))


class LoginRequest(BaseModel):
    username: str = Field(pattern=USERNAME_PATTERN)
    password: str = Field(min_length=8, max_length=20)


class AuthResponse(BaseModel):
    user: User
    csrf_token: str


@router.post("/login", response_model=AuthResponse)
def login(body: LoginRequest, request: Request, response: Response) -> AuthResponse:
    if request.headers.get("X-Requested-With") != "stock-web":
        raise HTTPException(status_code=403, detail="请求校验失败")
    now = utcnow()
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM user_account WHERE username = %s FOR UPDATE", (body.username,))
            row = cursor.fetchone()
            locked = row is not None and row["locked_until"] is not None and row["locked_until"] > now
            if locked:
                raise HTTPException(status_code=429, detail="登录失败次数过多，请稍后重试")
            valid = verify_password(body.password, row["password_hash"] if row else DUMMY_HASH)
            if row is None or not row["enabled"] or not valid:
                if row is not None:
                    attempts = (row["failed_attempts"] if row["locked_until"] is None else 0) + 1
                    cursor.execute(
                        "UPDATE user_account SET failed_attempts = %s, locked_until = %s WHERE id = %s",
                        (attempts, now + timedelta(minutes=5) if attempts >= 5 else None, row["id"]),
                    )
                conn.commit()
                raise HTTPException(status_code=401, detail="用户名或密码错误，或账号已停用")
            cursor.execute("UPDATE user_account SET failed_attempts = 0, locked_until = NULL WHERE id = %s", (row["id"],))
            cursor.execute("DELETE FROM user_session WHERE expires_at <= %s", (now,))
            old_token = request.cookies.get(COOKIE_NAME)
            if old_token:
                cursor.execute("DELETE FROM user_session WHERE token_hash = %s", (token_hash(old_token),))
            token = secrets.token_urlsafe(32)
            cursor.execute(
                "INSERT INTO user_session (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
                (token_hash(token), row["id"], now + timedelta(hours=settings.session_hours)),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    response.set_cookie(
        COOKIE_NAME, token, max_age=settings.session_hours * 3600,
        httponly=True, secure=settings.session_cookie_secure, samesite="strict", path="/api",
    )
    response.headers["Cache-Control"] = "no-store"
    return AuthResponse(user=User(id=row["id"], username=row["username"], role=row["role"]), csrf_token=csrf_token(token))


@router.get("/me", response_model=AuthResponse)
def me(request: Request, response: Response, user: User = Depends(current_user)) -> AuthResponse:
    response.headers["Cache-Control"] = "no-store"
    return AuthResponse(user=user, csrf_token=csrf_token(request.cookies[COOKIE_NAME]))


@router.post("/logout")
def logout(request: Request, response: Response, user: User = Depends(current_user)) -> dict:
    require_csrf(request)
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM user_session WHERE token_hash = %s", (token_hash(request.cookies[COOKIE_NAME]),))
        conn.commit()
    finally:
        conn.close()
    response.delete_cookie(COOKIE_NAME, path="/api", secure=settings.session_cookie_secure, httponly=True, samesite="strict")
    response.headers["Cache-Control"] = "no-store"
    return {"logged_out": True}

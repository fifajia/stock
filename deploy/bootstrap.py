"""Deployment-only initialization and smoke checks, executed in the backend image."""
import json
import sys
from http.cookies import SimpleCookie
from urllib.request import ProxyHandler, Request, build_opener

from app.core.auth import COOKIE_NAME, hash_password
from app.core.config import settings
from app.db.connection import get_connection


TABLES = {
    "stock", "trade_calendar", "daily_kline", "daily_kline_qfq", "watchlist",
    "collect_progress", "strategy", "strategy_result", "extreme_record",
    "app_user", "user_session", "operation_reminder", "v_latest_strategy_result",
}


def initialize() -> dict:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT table_name AS name FROM information_schema.tables WHERE table_schema = %s",
                (settings.mysql_db,),
            )
            missing = TABLES - {row["name"] for row in cursor.fetchall()}
            if missing:
                raise RuntimeError("缺少数据库表或视图：" + ", ".join(sorted(missing)))
            cursor.execute("SELECT strategy_key FROM strategy WHERE strategy_key = %s", ("extreme_value",))
            if cursor.fetchone() is None:
                raise RuntimeError("缺少 extreme_value 策略初始配置，请核对 schema.sql。")
            cursor.execute("SELECT id FROM app_user LIMIT 1 FOR UPDATE")
            if cursor.fetchone() is not None:
                cursor.execute(
                    "SELECT id FROM app_user WHERE role = %s AND enabled = %s LIMIT 1",
                    ("operator", 1),
                )
                if cursor.fetchone() is None:
                    raise RuntimeError("已有平台账号但无启用的 operator，请用 app.manage_users 调整账号后重试。")
                conn.commit()
                return {"created": False}
            password = "1qaz2wsX"
            cursor.execute(
                "INSERT INTO app_user (username, password_hash, role) VALUES (%s, %s, %s)",
                ("admin", hash_password(password), "operator"),
            )
        conn.commit()
        return {"created": True, "username": "admin", "password": password}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def verify(credentials: dict) -> None:
    # Explicit cookie forwarding also checks auth when TLS ends at an outer proxy.
    opener = build_opener(ProxyHandler({}))
    request = Request(
        "http://frontend/api/auth/login",
        data=json.dumps({"username": credentials["username"], "password": credentials["password"]}).encode(),
        headers={"Content-Type": "application/json", "X-Requested-With": "stock-web"},
    )
    with opener.open(request, timeout=15) as response:
        login = json.load(response)
        cookies = SimpleCookie()
        for header in response.headers.get_all("Set-Cookie", []):
            cookies.load(header)
    cookie = cookies[COOKIE_NAME]
    headers = {"Cookie": f"{COOKIE_NAME}={cookie.value}"}
    try:
        for path in ("/api/auth/me", "/api/watchlist"):
            with opener.open(Request("http://frontend" + path, headers=headers), timeout=15) as response:
                json.load(response)
    finally:
        logout = Request(
            "http://frontend/api/auth/logout", data=b"{}",
            headers={**headers, "Content-Type": "application/json", "X-CSRF-Token": login["csrf_token"]},
        )
        with opener.open(logout, timeout=15) as response:
            json.load(response)


if __name__ == "__main__":
    if sys.argv[1:] == ["init"]:
        print(json.dumps(initialize()))
    elif sys.argv[1:] == ["verify"]:
        verify(json.load(sys.stdin))
        print("通过 Nginx 登录、查询当前用户/股票池及退出验证。")
    else:
        raise SystemExit("Usage: bootstrap.py init|verify")

from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core.auth import COOKIE_NAME, User, csrf_token, current_user, hash_password, token_hash, utcnow, verify_password
from app.main import app


TOKEN = "a" * 43
PASSWORD = "a-long-test-password"
PASSWORD_HASH = hash_password(PASSWORD)
WRITE_REQUESTS = [
    ("POST", "/api/watchlist", {"code": "sh600000"}),
    ("DELETE", "/api/watchlist", {"codes": ["sh600000"]}),
    ("POST", "/api/watchlist/resync", {"code": "sh600000", "start_date": "2024-01-01", "end_date": "2024-01-31"}),
    ("POST", "/api/watchlist/sync-latest", {"codes": ["sh600000"]}),
    ("PUT", "/api/strategies/extreme_value", {"enabled": True, "params": {}}),
    ("POST", "/api/strategies/extreme_value/calculate/sh600000", None),
    ("PATCH", "/api/operation-reminders/1/status", {"status": "completed"}),
    ("PATCH", "/api/operation-reminders/status", {"ids": [1, 2], "status": "ignored"}),
]
READ_PATHS = [
    "/api/watchlist", "/api/watchlist/search?code=600000", "/api/kline/list",
    "/api/kline/sh600000", "/api/strategies", "/api/strategies/extreme_value/results/sh600000",
    "/api/operation-reminders",
    "/api/operation-reminders/pending-count",
]


def database(row=None):
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = row
    return connection, cursor


def account(**changes):
    return {
        "id": 1, "username": "alice", "role": "operator", "enabled": 1,
        "password_hash": PASSWORD_HASH, "failed_attempts": 0, "locked_until": None,
        **changes,
    }


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_password_hash_salted_and_verified():
    hashed = hash_password(PASSWORD)
    assert hashed != hash_password(PASSWORD)
    assert PASSWORD not in hashed
    assert verify_password(PASSWORD, hashed)
    assert not verify_password("incorrect", hashed)
    assert not verify_password(PASSWORD, "invalid")
    with pytest.raises(ValueError):
        hash_password("short")


@pytest.mark.parametrize("length", [8, 20])
def test_password_length_boundaries_accepted(length):
    from app.api.auth import LoginRequest

    password = "a" * length
    assert verify_password(password, hash_password(password))
    assert LoginRequest(username="alice", password=password).password == password


@pytest.mark.parametrize("length", [7, 21])
def test_password_length_outside_boundaries_rejected(length):
    from app.api.auth import LoginRequest

    password = "a" * length
    with pytest.raises(ValueError):
        hash_password(password)
    with pytest.raises(ValueError):
        LoginRequest(username="alice", password=password)


@pytest.mark.parametrize("path", READ_PATHS)
def test_all_reads_require_login(client, path):
    with patch("app.core.auth.get_connection") as connect:
        assert client.get(path).status_code == 401
        connect.assert_not_called()


@pytest.mark.parametrize("method,path,body", WRITE_REQUESTS)
def test_all_writes_require_login(client, method, path, body):
    with patch("app.core.auth.get_connection") as connect:
        assert client.request(method, path, json=body).status_code == 401
        connect.assert_not_called()


@pytest.mark.parametrize("method,path,body", WRITE_REQUESTS)
def test_reader_cannot_write_even_with_csrf(client, method, path, body):
    connection, cursor = database({"id": 1, "username": "alice", "role": "reader"})
    client.cookies.set(COOKIE_NAME, TOKEN)
    with patch("app.core.auth.get_connection", return_value=connection), patch("app.api.watchlist.get_connection") as business_db, patch("app.api.strategy.get_connection") as strategy_db, patch("app.api.watchlist.collector") as collector:
        response = client.request(method, path, json=body, headers={"X-CSRF-Token": csrf_token(TOKEN)})
        assert response.status_code == 403
        business_db.assert_not_called()
        strategy_db.assert_not_called()
        assert not collector.mock_calls
    assert len(cursor.execute.call_args_list) == 1


@pytest.mark.parametrize("method,path,body", WRITE_REQUESTS)
def test_operator_needs_csrf_for_every_write(client, method, path, body):
    app.dependency_overrides[current_user] = lambda: User(id=1, username="alice", role="operator")
    client.cookies.set(COOKIE_NAME, TOKEN)
    assert client.request(method, path, json=body).status_code == 403


@pytest.mark.parametrize("role", ["reader", "operator"])
def test_both_roles_can_read(client, role):
    connection, cursor = database()
    cursor.fetchall.return_value = []
    app.dependency_overrides[current_user] = lambda: User(id=1, username="alice", role=role)
    with patch("app.api.kline.get_connection", return_value=connection):
        assert client.get("/api/kline/list").json() == []


def test_operator_can_write_with_csrf(client):
    app.dependency_overrides[current_user] = lambda: User(id=1, username="alice", role="operator")
    client.cookies.set(COOKIE_NAME, TOKEN)
    with patch("app.api.watchlist.collector") as collector:
        collector.resync_kline.return_value = {"status": "success"}
        response = client.post("/api/watchlist/resync", json=WRITE_REQUESTS[2][2], headers={"X-CSRF-Token": csrf_token(TOKEN)})
        assert response.status_code == 200
        collector.resync_kline.assert_called_once_with("sh600000", "2024-01-01", "2024-01-31")


def test_login_cookie_session_and_me(client):
    connection, cursor = database(account())
    with patch("app.api.auth.get_connection", return_value=connection):
        response = client.post("/api/auth/login", json={"username": "alice", "password": PASSWORD}, headers={"X-Requested-With": "stock-web"})
    assert response.status_code == 200
    assert response.json()["user"] == {"id": 1, "username": "alice", "role": "operator"}
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/api" in cookie
    assert "Secure" not in cookie
    raw_token = client.cookies[COOKIE_NAME]
    insert = next(call for call in cursor.execute.call_args_list if call.args[0].startswith("INSERT INTO user_session"))
    assert insert.args[1][0] == token_hash(raw_token)
    assert raw_token not in str(cursor.execute.call_args_list)
    assert response.json()["csrf_token"] == csrf_token(raw_token)
    session_connection, session_cursor = database(response.json()["user"])
    with patch("app.core.auth.get_connection", return_value=session_connection):
        me = client.get("/api/auth/me")
    assert me.status_code == 200 and me.json() == response.json()
    query, params = session_cursor.execute.call_args.args
    assert "expires_at > %s" in query and "u.enabled = 1" in query
    assert params[0] == token_hash(raw_token)


def test_login_requires_same_origin_custom_header(client):
    with patch("app.api.auth.get_connection") as connect:
        assert client.post("/api/auth/login", json={"username": "alice", "password": PASSWORD}).status_code == 403
        connect.assert_not_called()


def test_https_cookie_configuration(client):
    connection, cursor = database(account())
    with patch("app.api.auth.get_connection", return_value=connection), patch("app.api.auth.settings.session_cookie_secure", True):
        response = client.post("/api/auth/login", json={"username": "alice", "password": PASSWORD}, headers={"X-Requested-With": "stock-web"})
    assert response.status_code == 200
    assert "Secure" in response.headers["set-cookie"]


def test_api_responses_are_not_cached(client):
    response = client.get("/api/watchlist")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("row", [None, account(enabled=0), account()])
def test_login_invalid_credentials_are_generic(client, row):
    connection, cursor = database(row)
    with patch("app.api.auth.get_connection", return_value=connection):
        response = client.post("/api/auth/login", json={"username": "alice", "password": "incorrect"}, headers={"X-Requested-With": "stock-web"})
    assert response.status_code == 401
    assert response.json()["detail"] == "用户名或密码错误，或账号已停用"
    assert not any(call.args[0].startswith("INSERT INTO user_session") for call in cursor.execute.call_args_list)


def test_fifth_failed_login_starts_cooldown(client):
    connection, cursor = database(account(failed_attempts=4))
    with patch("app.api.auth.get_connection", return_value=connection):
        response = client.post("/api/auth/login", json={"username": "alice", "password": "incorrect"}, headers={"X-Requested-With": "stock-web"})
    assert response.status_code == 401
    update = cursor.execute.call_args_list[-1]
    assert update.args[1][0] == 5
    assert update.args[1][1] > utcnow() + timedelta(minutes=4)
    connection.commit.assert_called_once()


def test_locked_user_cannot_login_even_with_correct_password(client):
    connection, cursor = database(account(failed_attempts=5, locked_until=utcnow() + timedelta(minutes=5)))
    with patch("app.api.auth.get_connection", return_value=connection):
        assert client.post("/api/auth/login", json={"username": "alice", "password": PASSWORD}, headers={"X-Requested-With": "stock-web"}).status_code == 429
    assert len(cursor.execute.call_args_list) == 1


def test_expired_cooldown_allows_login_and_resets_failures(client):
    connection, cursor = database(account(failed_attempts=5, locked_until=utcnow() - timedelta(minutes=1)))
    with patch("app.api.auth.get_connection", return_value=connection):
        response = client.post("/api/auth/login", json={"username": "alice", "password": PASSWORD}, headers={"X-Requested-With": "stock-web"})
    assert response.status_code == 200
    assert any("failed_attempts = 0" in call.args[0] for call in cursor.execute.call_args_list)


def test_cli_create_and_password_reset():
    from app.manage_users import main

    connection, cursor = database()
    with patch("app.manage_users.get_connection", return_value=connection), patch("app.manage_users.getpass", return_value=PASSWORD), patch("sys.argv", ["manage_users", "create", "alice", "--role", "reader"]):
        main()
    insert = cursor.execute.call_args_list[-1]
    assert insert.args[0].startswith("INSERT INTO user_account")
    assert insert.args[1][0] == "alice" and insert.args[1][2] == "reader"
    assert verify_password(PASSWORD, insert.args[1][1])
    connection, cursor = database({"id": 1})
    with patch("app.manage_users.get_connection", return_value=connection), patch("app.manage_users.getpass", return_value=PASSWORD), patch("sys.argv", ["manage_users", "password", "alice"]):
        main()
    assert any("password_hash = %s" in call.args[0] for call in cursor.execute.call_args_list)
    cursor.execute.assert_called_with("DELETE FROM user_session WHERE user_id = %s", (1,))


@pytest.mark.parametrize("arguments", [["role", "alice", "--role", "reader"], ["disable", "alice"], ["enable", "alice"]])
def test_cli_role_and_enabled_changes_revoke_sessions(arguments):
    from app.manage_users import main

    connection, cursor = database({"id": 1})
    with patch("app.manage_users.get_connection", return_value=connection), patch("sys.argv", ["manage_users", *arguments]):
        main()
    cursor.execute.assert_called_with("DELETE FROM user_session WHERE user_id = %s", (1,))
    connection.commit.assert_called_once()


def test_expired_revoked_or_disabled_session_rejected(client):
    connection, cursor = database()
    client.cookies.set(COOKIE_NAME, TOKEN)
    with patch("app.core.auth.get_connection", return_value=connection):
        assert client.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize("csrf", ["", "wrong", "b" * 64])
def test_logout_rejects_bad_csrf(client, csrf):
    app.dependency_overrides[current_user] = lambda: User(id=1, username="alice", role="reader")
    client.cookies.set(COOKIE_NAME, TOKEN)
    with patch("app.api.auth.get_connection") as connect:
        assert client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 403
        connect.assert_not_called()


def test_reader_can_logout_and_session_is_deleted(client):
    app.dependency_overrides[current_user] = lambda: User(id=1, username="alice", role="reader")
    client.cookies.set(COOKIE_NAME, TOKEN)
    connection, cursor = database()
    with patch("app.api.auth.get_connection", return_value=connection):
        response = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_token(TOKEN)})
    assert response.status_code == 200
    assert "Max-Age=0" in response.headers["set-cookie"]
    cursor.execute.assert_called_once_with("DELETE FROM user_session WHERE token_hash = %s", (token_hash(TOKEN),))
    connection.commit.assert_called_once()

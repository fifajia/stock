"""真实SQL事务回归：只保留最新新增点、前复权快照和人工确认。"""
import sqlite3
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.operation_reminders import BatchConfirmationRequest, ConfirmationRequest, confirm_reminder, confirm_reminders, list_reminders, pending_count
from app.api.strategy import get_extreme_results
from app.core.auth import COOKIE_NAME, User, csrf_token, current_user
from app.main import app
from app.strategy.strategies.extreme_value import ExtremeValueStrategy, summarize_records
from app.strategy.reminders import save_latest_reminder

CODE = "sh600000"
USER = User(id=1, username="operator", role="operator")


@pytest.fixture
def database():
    db = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_DECLTYPES, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE stock_info (code TEXT PRIMARY KEY, name TEXT);
        INSERT INTO stock_info VALUES ('sh600000', '浦发银行'), ('sz000001', '平安银行'), ('sh600001', '测试股票');
        CREATE TABLE user_account (id INTEGER PRIMARY KEY, username TEXT);
        INSERT INTO user_account VALUES (1, 'operator');
        CREATE TABLE stock_daily_kline (code TEXT, trade_date DATE, close NUMERIC, qfq_close NUMERIC,
                                       high NUMERIC, low NUMERIC, qfq_high NUMERIC, qfq_low NUMERIC);
        CREATE TABLE strategy_config (strategy_key TEXT PRIMARY KEY, params TEXT);
        CREATE TABLE strategy_extreme_record (
            id INTEGER PRIMARY KEY, code TEXT, trade_date DATE, record_type TEXT,
            price NUMERIC, close_price NUMERIC, reason TEXT, cycle_no INTEGER,
            is_latest_extreme INTEGER, recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            execution_date DATE, execution_price NUMERIC, trade_no INTEGER, trade_qty INTEGER,
            trade_amount NUMERIC, position_qty_after INTEGER, cash_after NUMERIC, realized_pnl NUMERIC,
            UNIQUE(code, execution_date)
        );
        CREATE TABLE reminder_operation (
            id INTEGER PRIMARY KEY, code TEXT, strategy_key TEXT, trade_date DATE,
            reminder_type TEXT, price NUMERIC, reason TEXT, status TEXT DEFAULT 'pending',
            confirmed_by INTEGER, confirmed_at TIMESTAMP, created_at TIMESTAMP,
            UNIQUE(code, strategy_key, trade_date)
        );
    """)
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    sql_cursor = db.cursor()

    def execute(sql, params=()):
        sql_cursor.execute(sql.replace("%s", "?").replace(" FOR UPDATE", ""), params)
        cursor.rowcount = sql_cursor.rowcount

    cursor.execute.side_effect = execute
    def executemany(sql, rows):
        sql_cursor.executemany(sql.replace("%s", "?"), [
            tuple(str(value) if isinstance(value, Decimal) else value for value in row) for row in rows
        ])

    cursor.executemany.side_effect = executemany
    cursor.fetchone.side_effect = lambda: (dict(row) if (row := sql_cursor.fetchone()) is not None else None)
    cursor.fetchall.side_effect = lambda: [dict(row) for row in sql_cursor.fetchall()]
    conn.commit.side_effect = db.commit
    conn.rollback.side_effect = db.rollback
    with patch("app.strategy.strategies.extreme_value.get_connection", return_value=conn), \
         patch("app.api.strategy.get_connection", return_value=conn), \
         patch("app.api.operation_reminders.get_connection", return_value=conn):
        yield db, conn
    db.close()


def calculate(db, prices, *, display_prices=None, code=CODE):
    """显式调用独立提醒服务构造测试数据；产品回测不再调用该服务。"""
    days = pd.date_range("2020-01-01", periods=len(prices))
    db.execute("DELETE FROM stock_daily_kline WHERE code = ?", (code,))
    display = display_prices if display_prices is not None else [price / 10 + 1 for price in prices]
    db.executemany("INSERT INTO stock_daily_kline VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   [(code, day.date(), price, display[index] if index < len(display) else None, price, price,
                     display[index] if index < len(display) else None, display[index] if index < len(display) else None)
                    for index, (day, price) in enumerate(zip(days, prices))])
    db.commit()
    data = pd.DataFrame({"trade_date": days, "open": prices, "close": prices, "high": prices, "low": prices})
    result = ExtremeValueStrategy().calculate_and_save(data, {"code": code})
    records = summarize_records(result["records"], str(days[0].date()), str(days[-1].date()),
                                [{"trade_date": str(day.date()), "close": price} for day, price in zip(days, prices)])["records"]
    cursor = db.cursor()
    adapter = MagicMock()
    adapter.execute.side_effect = lambda sql, params: cursor.execute(sql.replace("%s", "?"), params)
    adapter.fetchone.side_effect = lambda: dict(cursor.fetchone())
    adapter.fetchall.side_effect = lambda: [dict(row) for row in cursor.fetchall()]
    try:
        save_latest_reminder(adapter, code, records)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result


def reminders(db):
    return [dict(row) for row in db.execute("SELECT * FROM reminder_operation ORDER BY trade_date")]


def test_first_calculation_only_saves_last_b_after_multiple_b_s(database):
    db, _ = database
    calculate(db, [40, 100, 65, 68, 64, 67])
    rows = reminders(db)
    assert len(rows) == 1
    assert (rows[0]["trade_date"], rows[0]["reminder_type"], rows[0]["price"]) == (date(2020, 1, 6), "rebuy", 7.7)
    assert rows[0]["status"] == "pending"
    assert rows[0]["confirmed_at"] is None
    assert rows[0]["confirmed_by"] is None
    assert "strategy_params" not in rows[0]


def test_no_bs_writes_nothing_and_next_calculation_starts_normally(database):
    db, _ = database
    calculate(db, [40, 100])
    assert len(reminders(db)) == 1
    assert reminders(db)[0]["reminder_type"] == "rebuy"
    calculate(db, [40, 100, 65])
    assert len(reminders(db)) == 2
    assert reminders(db)[-1]["reminder_type"] == "warning_sell"


def test_later_calculation_adds_only_latest_new_point(database):
    db, _ = database
    calculate(db, [40, 100, 65])
    calculate(db, [40, 100, 65, 68, 64, 67])
    rows = reminders(db)
    assert [row["trade_date"] for row in rows] == [date(2020, 1, 3), date(2020, 1, 6)]
    assert [row["status"] for row in rows] == ["ignored", "pending"]
    assert rows[0]["confirmed_by"] is None
    assert rows[0]["confirmed_at"] is None
    assert pending_count() == {"pending_count": 1}


@pytest.mark.parametrize("status", ["pending", "completed", "ignored"])
def test_recalculation_does_not_modify_or_duplicate_existing_reminder(database, status):
    db, _ = database
    calculate(db, [40, 100, 65, 68, 64, 67])
    row = reminders(db)[0]
    if status != "pending":
        confirm_reminder(row["id"], ConfirmationRequest(status=status), USER)
    original = reminders(db)
    calculate(db, [40, 100, 65, 68, 64, 67], display_prices=[10, 20, 30, 40, 50, 60])
    assert reminders(db) == original
    # 收缩历史、改变旧信号都不回退去重边界。
    calculate(db, [40, 100, 65, 68, 64])
    assert reminders(db) == original


def test_reset_produces_latest_clear_sell_and_cross_cycle_only_one(database):
    db, _ = database
    calculate(db, [40, 100, 65, 68, 30])
    row = reminders(db)[0]
    assert (row["trade_date"], row["reminder_type"], row["price"]) == (date(2020, 1, 5), "clear_sell", 4)
    assert "75%" in row["reason"]
    assert row["reason"] == next(event["display_reason"] for event in get_extreme_results(CODE)["records"]
                                 if event["record_type"] == "cycle_reset")


def test_floor_reason_matches_details_and_uses_real_qfq_price(database):
    db, _ = database
    calculate(db, [40, 100, 65, 60, 63, 59], display_prices=[5, 11, 7.5, 7, 7.3, 6.9])
    row = reminders(db)[0]
    event = next(event for event in get_extreme_results(CODE)["records"]
                 if event["record_type"] == "warning" and event["trade_date"] == "2020-01-06")
    assert row["reason"] == event["display_reason"] == "跌破前期低点（7.00-2020-01-04），再买入后未突破前高"
    assert row["price"] == 6.9


def test_latest_qfq_rebuilds_display_without_rewriting_signals(database):
    db, _ = database
    calculate(db, [40, 100, 95, 65, 50], display_prices=[4, 10, 9.5, 6.5, 5])
    # 保留一个已确认卖出提醒，独立于最后的周期结束事件。
    db.execute("UPDATE reminder_operation SET trade_date = ? WHERE code = ?", ("2020-01-04", CODE))
    db.commit()
    reminder = reminders(db)[0]
    confirm_reminder(reminder["id"], ConfirmationRequest(status="completed"), USER)
    stored = reminders(db)
    old = get_extreme_results(CODE)
    assert old["display_periods"][0]["high"]["trade_date"] == "2020-01-02"

    for day, close in (("2020-01-01", 3), ("2020-01-02", 8), ("2020-01-03", 9), ("2020-01-04", 5)):
        db.execute("UPDATE stock_daily_kline SET qfq_close = ?, qfq_high = ?, qfq_low = ? WHERE code = ? AND trade_date = ?", (close, close, close, CODE, day))
    db.commit()

    updated = get_extreme_results(CODE)
    period = updated["display_periods"][0]
    assert (period["high"]["trade_date"], period["high"]["price"]) == ("2020-01-03", 9)
    assert (period["low"]["trade_date"], period["low"]["price"]) == ("2020-01-04", 5)
    assert period["cycle_start"]["price"] == 3
    assert "止损参考价 6.60" in period["warnings"][0]["display_reason"]
    assert [(row["id"], row["trade_date"], row["price"]) for row in updated["records"]] == [
        (row["id"], row["trade_date"], row["price"]) for row in old["records"]
    ]
    visible = list_reminders(code=CODE, page=1, page_size=10)["items"][0]
    assert (visible["id"], visible["price"], visible["status"], visible["confirmed_by"]) == (
        reminder["id"], 5, "completed", USER.id
    )
    assert reminders(db) == stored


def test_missing_qfq_does_not_undo_separate_backtest(database):
    db, conn = database
    calculate(db, [40, 100])
    with pytest.raises(ValueError, match="真实前复权价格"):
        calculate(db, [40, 100, 65], display_prices=[5, 11])
    assert len(reminders(db)) == 1
    assert db.execute("SELECT COUNT(*) FROM strategy_extreme_record WHERE record_type = 'warning'").fetchone()[0] == 1
    conn.rollback.assert_not_called()


@pytest.mark.parametrize("status", ["completed", "ignored"])
def test_confirmation_sets_server_time_and_cannot_be_changed(database, status):
    db, _ = database
    calculate(db, [40, 100, 65])
    reminder_id = reminders(db)[0]["id"]
    fixed = datetime(2026, 11, 28, 5, 30)
    with patch("app.api.operation_reminders.utcnow", return_value=fixed):
        result = confirm_reminder(reminder_id, ConfirmationRequest(status=status), USER)
    assert result["confirmed_at"] == "2026-11-28T05:30:00+00:00"
    assert result["confirmed_username"] == "operator"
    assert result["confirmed_by"] == 1
    original = reminders(db)
    with pytest.raises(HTTPException) as error:
        confirm_reminder(reminder_id, ConfirmationRequest(status="completed"), USER)
    assert error.value.status_code == 409
    assert reminders(db) == original


def test_list_filters_pagination_and_reader_access(database):
    db, _ = database
    calculate(db, [40, 100, 65])
    confirm_reminder(reminders(db)[0]["id"], ConfirmationRequest(status="completed"), USER)
    calculate(db, [40, 100, 65, 68])
    calculate(db, [40, 100, 30], code="sz000001")
    app.dependency_overrides[current_user] = lambda: User(id=2, username="reader", role="reader")
    try:
        with TestClient(app) as client:
            result = client.get("/api/operation-reminders?page_size=1").json()
            assert (result["total"], result["pending_count"], len(result["items"])) == (3, 2, 1)
            assert result["items"][0]["trade_date"] == "2020-01-04"
            result = client.get("/api/operation-reminders?status=completed&code=600000").json()
            assert result["total"] == 1 and result["items"][0]["confirmed_at"] is not None
            result = client.get("/api/operation-reminders?reminder_type=clear_sell").json()
            assert result["total"] == 1 and result["items"][0]["code"] == "sz000001"
            assert client.get("/api/operation-reminders?page=0").status_code == 422
            assert client.get("/api/operation-reminders?code=invalid").status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_operator_confirmation_route_and_missing_record(database):
    db, _ = database
    calculate(db, [40, 100, 65])
    app.dependency_overrides[current_user] = lambda: USER
    token = "a" * 43
    try:
        with TestClient(app) as client:
            client.cookies.set(COOKIE_NAME, token)
            headers = {"X-CSRF-Token": csrf_token(token)}
            response = client.patch("/api/operation-reminders/1/status", json={"status": "completed"}, headers=headers)
            assert response.status_code == 200 and response.json()["confirmed_at"]
            assert client.patch("/api/operation-reminders/1/status", json={"status": "pending"}, headers=headers).status_code == 422
            assert client.patch("/api/operation-reminders/999/status", json={"status": "ignored"}, headers=headers).status_code == 404
    finally:
        app.dependency_overrides.clear()


def create_three_reminders(db):
    calculate(db, [40, 100, 65])
    calculate(db, [40, 100, 65, 68], code="sh600001")
    calculate(db, [40, 100, 30], code="sz000001")
    return [row["id"] for row in reminders(db)]


@pytest.mark.parametrize("status", ["completed", "ignored"])
def test_batch_confirmation_deduplicates_and_sets_same_time(database, status):
    db, _ = database
    first, second, third = create_three_reminders(db)
    fixed = datetime(2026, 11, 28, 7, 15)
    with patch("app.api.operation_reminders.utcnow", return_value=fixed):
        result = confirm_reminders(BatchConfirmationRequest(ids=[second, first, second], status=status), USER)
    assert result == {"ids": sorted([first, second]), "status": status, "updated": 2,
                      "confirmed_at": "2026-11-28T07:15:00+00:00"}
    rows = {row["id"]: row for row in reminders(db)}
    for reminder_id in (first, second):
        assert rows[reminder_id]["status"] == status
        assert rows[reminder_id]["confirmed_by"] == USER.id
        assert rows[reminder_id]["confirmed_at"] == fixed
    assert rows[third]["status"] == "pending"
    assert pending_count() == {"pending_count": 1}


@pytest.mark.parametrize("problem", ["missing", "completed", "ignored"])
def test_batch_rejects_invalid_selection_without_partial_confirmation(database, problem):
    db, conn = database
    first, second, _ = create_three_reminders(db)
    if problem == "missing":
        second = 999
    else:
        confirm_reminder(second, ConfirmationRequest(status=problem), USER)
    original = reminders(db)
    with pytest.raises(HTTPException) as error:
        confirm_reminders(BatchConfirmationRequest(ids=[first, second], status="completed"), USER)
    assert error.value.status_code == (404 if problem == "missing" else 409)
    assert reminders(db) == original
    conn.rollback.assert_called_once()


def test_batch_write_failure_rolls_back_all_updates(database):
    db, conn = database
    ids = create_three_reminders(db)
    db.executescript("""
        CREATE TRIGGER reject_second_confirmation BEFORE UPDATE ON reminder_operation
        WHEN OLD.id = 2 BEGIN SELECT RAISE(ABORT, 'confirmation failed'); END;
    """)
    original = reminders(db)
    with pytest.raises(sqlite3.IntegrityError, match="confirmation failed"):
        confirm_reminders(BatchConfirmationRequest(ids=ids, status="ignored"), USER)
    assert reminders(db) == original
    conn.rollback.assert_called_once()


def test_batch_route_and_pending_count_for_reader_and_operator(database):
    db, _ = database
    ids = create_three_reminders(db)
    token = "a" * 43
    try:
        with TestClient(app) as client:
            app.dependency_overrides[current_user] = lambda: User(id=2, username="reader", role="reader")
            assert client.get("/api/operation-reminders/pending-count").json() == {"pending_count": 3}
            app.dependency_overrides[current_user] = lambda: USER
            client.cookies.set(COOKIE_NAME, token)
            headers = {"X-CSRF-Token": csrf_token(token)}
            response = client.patch("/api/operation-reminders/status", json={"ids": ids, "status": "completed"}, headers=headers)
            assert response.status_code == 200
            assert response.json()["updated"] == 3
            assert client.get("/api/operation-reminders/pending-count").json() == {"pending_count": 0}
            assert client.patch("/api/operation-reminders/status", json={"ids": ids, "status": "ignored"}, headers=headers).status_code == 409
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("ids", [[], [0], [-1], [True], [1.5], ["1"], list(range(1, 102))])
def test_batch_invalid_ids_are_rejected(ids):
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        BatchConfirmationRequest(ids=ids, status="completed")


@pytest.mark.parametrize("status", ["completed", "ignored"])
def test_new_signal_preserves_manually_confirmed_reminders(database, status):
    db, _ = database
    calculate(db, [40, 100, 65])
    confirm_reminder(reminders(db)[0]["id"], ConfirmationRequest(status=status), USER)
    original = reminders(db)[0]
    calculate(db, [40, 100, 65, 68])
    assert reminders(db)[0] == original
    assert reminders(db)[1]["status"] == "pending"


def test_new_signal_ignores_all_old_pending_only_for_same_stock(database):
    db, _ = database
    calculate(db, [40, 100, 65])
    calculate(db, [40, 100, 65], code="sz000001")
    db.execute(
        "INSERT INTO reminder_operation (code, strategy_key, trade_date, status) VALUES (?, ?, ?, ?)",
        (CODE, "extreme_value", date(2020, 1, 2), "pending"),
    )
    db.commit()
    calculate(db, [40, 100, 65, 68])
    rows = reminders(db)
    assert [row["status"] for row in rows if row["code"] == CODE] == ["ignored", "ignored", "pending"]
    assert [row["status"] for row in rows if row["code"] == "sz000001"] == ["pending"]


def test_insert_failure_rolls_back_auto_ignore_but_preserves_separate_backtest(database):
    db, conn = database
    calculate(db, [40, 100, 65])
    original = reminders(db)
    db.executescript("""
        CREATE TRIGGER reject_new_reminder BEFORE INSERT ON reminder_operation
        BEGIN SELECT RAISE(ABORT, 'reminder insert failed'); END;
    """)
    with pytest.raises(sqlite3.IntegrityError, match="reminder insert failed"):
        calculate(db, [40, 100, 65, 68])
    assert reminders(db) == original
    assert db.execute("SELECT COUNT(*) FROM strategy_extreme_record WHERE record_type = 'rebuy'").fetchone()[0] == 2
    conn.rollback.assert_not_called()


def test_next_open_fills_are_saved_and_summarized(database):
    db, conn = database
    days = pd.bdate_range("2020-01-02", periods=7)
    opens = [42, 50, 80, 65, 55, 53, 54]
    closes = [35, 80, 60, 63, 64, 54, 57]
    highs = [max(o, c) for o, c in zip(opens, closes)]
    lows = [35, 50, 60, 63, 49, 53, 54]
    db.executemany("INSERT INTO stock_daily_kline VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   [(CODE, day.date(), c, c, h, l, h, l)
                    for day, c, h, l in zip(days, closes, highs, lows)])
    db.commit()
    data = pd.DataFrame({"trade_date": days, "open": opens, "close": closes, "high": highs, "low": lows})
    ExtremeValueStrategy().calculate_and_save(data, {"code": CODE})
    cursor = conn.cursor.return_value.__enter__.return_value
    fetchall = cursor.fetchall.side_effect

    def fetch_mysql_rows():
        rows = fetchall()
        for row in rows:
            for key in ("execution_price", "trade_amount", "cash_after", "realized_pnl"):
                if row.get(key) is not None:
                    row[key] = Decimal(str(row[key]))
        return rows

    cursor.fetchall.side_effect = fetch_mysql_rows
    app.dependency_overrides[current_user] = lambda: USER
    try:
        response = TestClient(app).get(f"/api/strategies/extreme_value/results/{CODE}")
    finally:
        app.dependency_overrides.pop(current_user)
    assert response.status_code == 200
    result = response.json()
    period, = result["display_periods"]
    assert (period["status"], period["start_date"], period["end_date"]) == ("current", "2020-01-02", None)
    fills = [e for e in result["records"] if e["execution_date"]]
    assert all(isinstance(e["execution_price"], (int, float)) for e in fills)
    assert [(e["trade_date"], str(e["execution_date"]), e["execution_price"], e["trade_qty"],
             e["cash_after"], e["realized_pnl"]) for e in fills] == [
        ("2020-01-02", "2020-01-03", 50, 1000, 0, None),
        ("2020-01-06", "2020-01-07", 65, 1000, 65000, 15000),
        ("2020-01-07", "2020-01-08", 55, 1100, 4500, None),
        ("2020-01-08", "2020-01-09", 53, 1100, 62800, -2200),
    ]
    pending = [e for e in result["records"] if e["record_type"] == "rebuy" and e["execution_date"] is None]
    assert [e["trade_date"] for e in pending] == ["2020-01-10"]
    assert result["trade_summary"] == {
        "initial_amount": 50000, "buy_count": 2, "sell_count": 2, "win_rate": 50,
        "realized_pnl": 12800, "position_qty": 0, "cash": 62800,
        "total_assets": 62800, "total_pnl": 12800,
    }
    assert reminders(db) == []

import sqlite3
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, Mock

import pandas as pd
import pytest

from app.api.kline import get_kline, list_kline_stocks
from app.api.watchlist import list_watchlist
from app.collector.service import CollectorService


@pytest.fixture
def storage(monkeypatch):
    database = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_DECLTYPES)
    database.row_factory = sqlite3.Row
    database.create_function("SUBSTRING", 2, lambda value, start: value[start - 1:])
    database.executescript("""
        CREATE TABLE stock_info (
            code TEXT PRIMARY KEY, name TEXT, market TEXT, group_name TEXT, sort_order INTEGER,
            remark TEXT, first_kline_date DATE, last_kline_date DATE, basic_synced INTEGER,
            collect_status TEXT, error_msg TEXT, collect_updated_at TEXT
        );
        INSERT INTO stock_info VALUES ('sh600000', '浦发银行', 'SH', '默认', 0, '',
            '2020-01-01', '2020-01-02', 1, 'success', '', '2020-01-02 18:00:00');
        CREATE TABLE stock_daily_kline (
            code TEXT, trade_date DATE, open NUMERIC, high NUMERIC, low NUMERIC, close NUMERIC,
            pre_close NUMERIC, volume INTEGER, amount NUMERIC, source TEXT,
            qfq_open NUMERIC, qfq_high NUMERIC, qfq_low NUMERIC, qfq_close NUMERIC,
            PRIMARY KEY(code, trade_date)
        );
        INSERT INTO stock_daily_kline VALUES ('sh600000', '2020-01-01', 20, 22, 18, 21,
            NULL, 10000, 0, 'test', 10, 11, 9, 10.5);
        INSERT INTO stock_daily_kline VALUES ('sh600000', '2020-01-02', 18, 20, 16, 19,
            NULL, 20000, 0, 'test', 9, 10, 8, 9.5);
        CREATE TABLE strategy_extreme_record (id INTEGER PRIMARY KEY, code TEXT, trade_date DATE,
            record_type TEXT, price NUMERIC);
        INSERT INTO strategy_extreme_record VALUES (1, 'sh600000', '2020-01-01', 'high', 21);
        CREATE TABLE reminder_operation (code TEXT, status TEXT);
        INSERT INTO reminder_operation VALUES ('sh600000', 'pending');
    """)
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    sql_cursor = database.cursor()

    def execute(sql, params=()):
        sql_cursor.execute(sql.replace("%s", "?").replace(" FOR UPDATE", ""), params)

    def executemany(sql, rows):
        sql_cursor.executemany(sql.replace("%s", "?"), [
            tuple(str(value) if isinstance(value, Decimal) else value for value in row) for row in rows
        ])

    def fetchall():
        rows = [dict(row) for row in sql_cursor.fetchall()]
        for row in rows:
            for key in ("first_date", "last_date"):
                if isinstance(row.get(key), str):
                    row[key] = date.fromisoformat(row[key])
        return rows

    cursor.execute.side_effect = execute
    cursor.executemany.side_effect = executemany
    cursor.fetchone.side_effect = lambda: dict(row) if (row := sql_cursor.fetchone()) else None
    cursor.fetchall.side_effect = fetchall
    connection.commit.side_effect = database.commit
    connection.rollback.side_effect = database.rollback
    for module in ("app.api.kline", "app.api.watchlist", "app.collector.service"):
        monkeypatch.setattr(module + ".get_connection", lambda: connection)
    yield database, connection
    database.close()


def test_merged_stock_queries_keep_prices_drawdown_and_reminder(storage):
    result = list_watchlist()[0]
    assert result["last_close"] == 19
    assert result["latest_high_price"] == 21
    assert result["display_last_close"] == 9.5
    assert result["display_high_price"] == 10.5
    assert result["has_pending_reminder"] is True
    assert result["drawdown_percent"] == pytest.approx(2 / 21 * 100)
    assert result["collect_status"] == "success"
    assert list_kline_stocks()[0]["count"] == 2


def test_merged_kline_returns_both_prices_with_same_limit(storage):
    result = get_kline("sh600000", start=None, end=None, limit=1)
    assert result["total"] == 2
    assert result["count"] == 1
    assert result["items"][0]["close"] == 19
    assert result["qfq_items"][0]["close"] == 9.5
    assert result["qfq_items"][0]["volume"] == 20000


def test_incomplete_qfq_still_reports_error_before_limit(storage):
    database, _ = storage
    database.execute("UPDATE stock_daily_kline SET qfq_open=NULL WHERE trade_date='2020-01-01'")
    result = get_kline("sh600000", start=None, end=None, limit=1)
    assert result["qfq_items"] == []
    assert "未完整同步" in result["qfq_error"]
    assert result["count"] == 1


def test_qfq_refresh_changes_only_qfq_fields(storage):
    database, _ = storage
    source = Mock()
    source.get_daily_kline.return_value = pd.DataFrame([
        {"trade_date": pd.Timestamp(day), "open": 8, "high": 9, "low": 7, "close": 8.5,
         "volume": 999, "source": "other"} for day in ("2020-01-01", "2020-01-02")
    ])
    before = [tuple(row) for row in database.execute(
        "SELECT open,high,low,close,volume,source FROM stock_daily_kline ORDER BY trade_date"
    )]
    assert CollectorService(source).refresh_qfq("sh600000", force=True) == 2
    assert [tuple(row) for row in database.execute(
        "SELECT open,high,low,close,volume,source FROM stock_daily_kline ORDER BY trade_date"
    )] == before
    assert [row[0] for row in database.execute("SELECT qfq_close FROM stock_daily_kline")] == [8.5, 8.5]


@pytest.mark.parametrize("empty_response, missing_qfq", [(False, False), (True, False), (False, True)])
def test_resync_with_fewer_qfq_dates_stops_without_deleting(storage, empty_response, missing_qfq):
    database, connection = storage
    if missing_qfq:
        database.execute("UPDATE stock_daily_kline SET qfq_open=NULL,qfq_high=NULL,qfq_low=NULL,qfq_close=NULL")
        database.commit()
    source = Mock()
    source.get_daily_kline.return_value = pd.DataFrame([
        {"trade_date": pd.Timestamp("2020-01-02"), "open": 18, "high": 20, "low": 16,
         "close": 19, "volume": 20000, "source": "test"}
    ])
    if empty_response:
        source.get_daily_kline.return_value = pd.DataFrame()
    before = [tuple(row) for row in database.execute("SELECT * FROM stock_daily_kline")]
    with pytest.raises(ValueError, match="重试3次.*本次未修改数据"):
        CollectorService(source).resync_kline("sh600000", "2020-01-01", "2020-01-02")
    assert [tuple(row) for row in database.execute("SELECT * FROM stock_daily_kline")] == before
    connection.rollback.assert_called_once()
    assert source.get_daily_kline.call_count == 4
    assert [call.args[1:] for call in source.get_daily_kline.call_args_list] == [
        ("2020-01-01", "2020-01-03"), ("2019-12-25", "2020-01-10"),
        ("2019-12-17", "2020-01-18"), ("2019-12-02", "2020-02-02"),
    ]


@pytest.mark.parametrize("complete_on_retry", [1, 2, 3])
def test_resync_retries_until_complete_and_filters_expanded_dates(storage, monkeypatch, complete_on_retry):
    database, _ = storage
    source = Mock()

    def frame(days):
        return pd.DataFrame([
            {"trade_date": pd.Timestamp(day), "open": 30, "high": 32, "low": 28,
             "close": 31, "volume": 20000, "source": "test"} for day in days
        ])

    incomplete = frame(["2020-01-02"])
    complete = frame(["2019-12-31", "2020-01-01", "2020-01-02", "2020-01-03"])
    source.get_daily_kline.side_effect = [incomplete] * complete_on_retry + [complete]
    service = CollectorService(source)
    monkeypatch.setattr(service, "refresh_qfq", Mock(side_effect=ValueError("refresh reached")))
    monkeypatch.setattr("app.collector.service._kline_upsert_sql", lambda count:
        "INSERT INTO stock_daily_kline(code,trade_date,open,high,low,close,volume,source) VALUES "
        + ",".join(["(?,?,?,?,?,?,?,?)"] * count))
    with pytest.raises(ValueError, match="refresh reached"):
        service.resync_kline("sh600000", "2020-01-01", "2020-01-02")
    assert source.get_daily_kline.call_count == complete_on_retry + 1
    assert [tuple(row) for row in database.execute("SELECT trade_date,close,qfq_close FROM stock_daily_kline ORDER BY trade_date")] == [
        (date(2020, 1, 1), 31, 10.5), (date(2020, 1, 2), 31, 9.5),
    ]


def test_resync_preserves_old_qfq_when_refresh_fails(storage, monkeypatch):
    database, _ = storage
    source = Mock()
    source.get_daily_kline.return_value = pd.DataFrame([
        {"trade_date": pd.Timestamp(day), "open": 30, "high": 32, "low": 28,
         "close": 31, "volume": 20000, "source": "test"}
        for day in ("2020-01-01", "2020-01-02")
    ])
    service = CollectorService(source)
    monkeypatch.setattr(service, "refresh_qfq", Mock(side_effect=ValueError("refresh failed")))
    original = [tuple(row) for row in database.execute(
        "SELECT qfq_open,qfq_high,qfq_low,qfq_close FROM stock_daily_kline ORDER BY trade_date"
    )]
    monkeypatch.setattr("app.collector.service._kline_upsert_sql", lambda count:
        "INSERT INTO stock_daily_kline(code,trade_date,open,high,low,close,volume,source) VALUES "
        + ",".join(["(?,?,?,?,?,?,?,?)"] * count))
    with pytest.raises(ValueError, match="refresh failed"):
        service.resync_kline("sh600000", "2020-01-01", "2020-01-02")
    assert [tuple(row) for row in database.execute(
        "SELECT qfq_open,qfq_high,qfq_low,qfq_close FROM stock_daily_kline ORDER BY trade_date"
    )] == original
    assert [row[0] for row in database.execute("SELECT close FROM stock_daily_kline")] == [31, 31]

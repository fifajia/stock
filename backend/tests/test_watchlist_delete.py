"""验证删除标的的数据范围和事务回滚，不连接真实数据库。"""
import sqlite3
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.watchlist import DeleteWatchlistRequest, delete_watchlist


@pytest.fixture
def deletion_db():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE stock (code TEXT);
        CREATE TABLE watchlist (code TEXT);
        CREATE TABLE collect_progress (code TEXT);
        CREATE TABLE daily_kline (code TEXT);
        CREATE TABLE strategy_result (code TEXT);
        CREATE TABLE extreme_record (code TEXT);
        CREATE TABLE daily_kline_qfq (code TEXT);
        CREATE TABLE operation_reminder (code TEXT);
        CREATE TABLE strategy (strategy_key TEXT);
        INSERT INTO strategy VALUES ('extreme_value');
        INSERT INTO stock VALUES ('sh600000'), ('sz000001');
        INSERT INTO watchlist SELECT code FROM stock;
        INSERT INTO collect_progress SELECT code FROM stock;
        INSERT INTO daily_kline SELECT code FROM stock;
        INSERT INTO daily_kline SELECT code FROM stock;
        INSERT INTO strategy_result SELECT code FROM stock;
        INSERT INTO extreme_record SELECT code FROM stock;
        INSERT INTO daily_kline_qfq SELECT code FROM stock;
        INSERT INTO operation_reminder SELECT code FROM stock;
        CREATE VIEW business_rows AS
            SELECT code FROM stock UNION ALL
            SELECT code FROM watchlist UNION ALL
            SELECT code FROM collect_progress UNION ALL
            SELECT code FROM daily_kline UNION ALL
            SELECT code FROM strategy_result UNION ALL
            SELECT code FROM extreme_record UNION ALL
            SELECT code FROM daily_kline_qfq UNION ALL
            SELECT code FROM operation_reminder;
    """)
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.execute.side_effect = lambda sql, params: db.execute(sql.replace("%s", "?"), params)
    connection.commit.side_effect = db.commit
    connection.rollback.side_effect = db.rollback
    with patch("app.api.watchlist.get_connection", return_value=connection):
        yield db, connection
    db.close()


def test_delete_removes_all_stock_data_and_preserves_other_stock(deletion_db):
    db, connection = deletion_db

    result = delete_watchlist(DeleteWatchlistRequest(codes=["600000"]))

    assert result == {"codes": ["sh600000"], "deleted": True}
    assert db.execute("SELECT code FROM business_rows WHERE code=?", ("sh600000",)).fetchall() == []
    assert db.execute("SELECT COUNT(*) FROM business_rows WHERE code=?", ("sz000001",)).fetchone() == (9,)
    assert db.execute("SELECT strategy_key FROM strategy").fetchall() == [("extreme_value",)]
    connection.commit.assert_called_once()
    connection.rollback.assert_not_called()
    connection.close.assert_called_once()


def test_delete_failure_rolls_back_preceding_deletions(deletion_db):
    db, connection = deletion_db
    db.executescript("""
        CREATE TRIGGER reject_kline_delete BEFORE DELETE ON daily_kline
        BEGIN SELECT RAISE(ABORT, 'delete failed'); END;
    """)

    with pytest.raises(sqlite3.IntegrityError, match="delete failed"):
        delete_watchlist(DeleteWatchlistRequest(codes=["sh600000", "sz000001"]))

    assert db.execute("SELECT COUNT(*) FROM business_rows WHERE code=?", ("sh600000",)).fetchone() == (9,)
    assert db.execute("SELECT COUNT(*) FROM business_rows WHERE code=?", ("sz000001",)).fetchone() == (9,)
    connection.commit.assert_not_called()
    connection.rollback.assert_called_once()
    connection.close.assert_called_once()


def test_batch_delete_cleans_all_selected_stocks(deletion_db):
    db, connection = deletion_db

    result = delete_watchlist(DeleteWatchlistRequest(codes=["600000", "sz000001", "sh600000"]))

    assert result == {"codes": ["sh600000", "sz000001"], "deleted": True}
    assert db.execute("SELECT COUNT(*) FROM business_rows").fetchone() == (0,)
    assert db.execute("SELECT strategy_key FROM strategy").fetchall() == [("extreme_value",)]
    connection.commit.assert_called_once()


def test_invalid_batch_does_not_delete_valid_stock(deletion_db):
    db, connection = deletion_db

    with pytest.raises(HTTPException) as error:
        delete_watchlist(DeleteWatchlistRequest(codes=["sh600000", "invalid"]))

    assert error.value.status_code == 400
    assert db.execute("SELECT COUNT(*) FROM business_rows").fetchone() == (18,)
    connection.cursor.assert_not_called()


def test_empty_batch_is_rejected():
    with pytest.raises(ValidationError):
        DeleteWatchlistRequest(codes=[])

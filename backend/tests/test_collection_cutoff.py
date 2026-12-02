from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock, Mock

import pandas as pd
import pytest

from app.collector.datasources.tencent_ws import TencentWSDataSource
from app.collector.service import CollectorService


def frame(days):
    return pd.DataFrame([
        {"trade_date": pd.Timestamp(day), "open": 10, "high": 11, "low": 9,
         "close": 10, "volume": 100, "source": "test"} for day in days
    ])


@pytest.fixture
def source():
    result = Mock()
    result.get_daily_kline.return_value = frame(["2026-12-01"])
    result.get_realtime_quote.return_value = {"sh600000": {"trade_date": "2026-12-02", "volume": 100}}
    return result


def freeze(monkeypatch, hour, minute):
    monkeypatch.setattr("app.collector.service.market_now", lambda:
        datetime(2026, 12, 2, hour, minute, tzinfo=timezone(timedelta(hours=8))))


def test_before_cutoff_skips_today_even_if_saved(monkeypatch, source):
    freeze(monkeypatch, 15, 29)
    result = CollectorService(source)._fetch_complete_kline(
        "sh600000", "2026-12-01", "2026-12-02", {date(2026, 12, 1), date(2026, 12, 2)})
    assert len(result) == 1
    source.get_daily_kline.assert_called_once()
    source.get_realtime_quote.assert_not_called()


@pytest.mark.parametrize("hour, minute", [(15, 30), (15, 31), (20, 0)])
def test_after_cutoff_requires_today_with_trades(monkeypatch, source, hour, minute):
    freeze(monkeypatch, hour, minute)
    with pytest.raises(ValueError, match="重试3次.*2026-12-02"):
        CollectorService(source)._fetch_complete_kline("sh600000", "2026-12-01", "2026-12-02")
    assert source.get_daily_kline.call_count == 4


@pytest.mark.parametrize("trade_date, volume", [("2026-12-01", 100), ("2026-12-02", 0)])
def test_closed_market_or_suspension_does_not_require_today(monkeypatch, source, trade_date, volume):
    freeze(monkeypatch, 16, 0)
    source.get_realtime_quote.return_value = {"sh600000": {"trade_date": trade_date, "volume": volume}}
    result = CollectorService(source)._fetch_complete_kline("sh600000", "2026-12-01", "2026-12-02")
    assert len(result) == 1
    source.get_daily_kline.assert_called_once()


def test_after_cutoff_recovers_today_then_filters_extra_dates(monkeypatch, source):
    freeze(monkeypatch, 16, 0)
    source.get_daily_kline.side_effect = [frame(["2026-12-01"]),
        frame(["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"])]
    result = CollectorService(source)._fetch_complete_kline("sh600000", "2026-12-01", "2026-12-02")
    assert result["trade_date"].dt.strftime("%Y-%m-%d").tolist() == ["2026-12-01", "2026-12-02"]
    assert source.get_daily_kline.call_count == 2


def test_before_cutoff_still_checks_missing_history(monkeypatch, source):
    freeze(monkeypatch, 14, 0)
    with pytest.raises(ValueError, match="2026-11-30"):
        CollectorService(source)._fetch_complete_kline(
            "sh600000", "2026-11-30", "2026-12-02", {date(2026, 11, 30)})
    assert source.get_daily_kline.call_count == 4


def test_missing_quote_date_is_not_treated_as_market_closed(monkeypatch, source):
    freeze(monkeypatch, 16, 0)
    source.get_realtime_quote.return_value = {}
    with pytest.raises(ValueError, match="无法确认当天成交日期"):
        CollectorService(source)._fetch_complete_kline("sh600000", "2026-12-01", "2026-12-02")


def test_historical_request_never_checks_today(monkeypatch, source):
    freeze(monkeypatch, 16, 0)
    CollectorService(source)._fetch_complete_kline("sh600000", "2026-12-01", "2026-12-01")
    source.get_realtime_quote.assert_not_called()


@pytest.mark.parametrize("returned_days", [["2026-12-01"], ["2026-12-01", "2026-12-02"]])
def test_request_end_plus_one_is_not_required_or_saved(monkeypatch, source, returned_days):
    freeze(monkeypatch, 16, 0)
    source.get_daily_kline.return_value = frame(returned_days)
    result = CollectorService(source)._fetch_complete_kline(
        "sh600000", "2026-12-01", "2026-12-01", {date(2026, 12, 1), date(2026, 12, 2)})
    source.get_daily_kline.assert_called_once_with("sh600000", "2026-12-01", "2026-12-02")
    source.get_realtime_quote.assert_not_called()
    assert result["trade_date"].dt.strftime("%Y-%m-%d").tolist() == ["2026-12-01"]


@pytest.mark.parametrize("hour", [14, 16])
def test_present_today_is_kept_without_extra_quote(monkeypatch, source, hour):
    freeze(monkeypatch, hour, 0)
    source.get_daily_kline.return_value = frame(["2026-12-01", "2026-12-02"])
    result = CollectorService(source)._fetch_complete_kline("sh600000", "2026-12-01", "2026-12-02")
    assert len(result) == 2
    source.get_daily_kline.assert_called_once()
    source.get_realtime_quote.assert_not_called()


def test_qfq_skips_in_progress_today_before_cutoff(monkeypatch, source):
    freeze(monkeypatch, 15, 29)
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = [
        {"trade_date": date(2026, 12, 1), "saved_date": date(2026, 12, 1),
         "open": 10, "high": 11, "low": 9, "close": 10},
        {"trade_date": date(2026, 12, 2), "saved_date": None,
         "open": None, "high": None, "low": None, "close": None},
    ]
    monkeypatch.setattr("app.collector.service.get_connection", lambda: connection)
    assert CollectorService(source).refresh_qfq("sh600000") == 0
    assert source.get_daily_kline.call_count == 1
    cursor.executemany.assert_not_called()


def test_quote_exposes_source_trade_date(monkeypatch):
    source = TencentWSDataSource()
    fields = [""] * 46
    fields[1] = "浦发银行"
    fields[6] = "10"
    fields[30] = "20261202150000"
    monkeypatch.setattr(source, "_http_get", lambda *args, **kwargs: 'v_sh600000="' + "~".join(fields) + '";')
    quote = source.get_realtime_quote(["sh600000"])["sh600000"]
    assert quote["trade_date"] == "2026-12-02"
    assert quote["volume"] == 1000

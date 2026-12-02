from datetime import date
from decimal import Decimal
from unittest.mock import Mock, MagicMock

import pandas as pd
import pytest

from app.collector.service import CollectorService


@pytest.mark.parametrize("recover_after, repriced", [
    (0, False), (0, True), (7, False), (15, False), (30, False), (None, False),
])
def test_refresh_qfq_compares_last_five_before_updating(monkeypatch, recover_after, repriced):
    dates = pd.date_range("2020-01-01", periods=45)
    days = dates.strftime("%Y-%m-%d").tolist()
    fields = ("open", "high", "low", "close")
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = [
        {"trade_date": date.fromisoformat(day), "saved_date": day if day != days[-1] else None,
         **dict.fromkeys(fields, Decimal("10.0000"))}
        for day in days
    ]
    monkeypatch.setattr("app.collector.service.get_connection", lambda: conn)

    sample_start = dates[-6]
    short_end = (dates[-1] + pd.Timedelta(days=1)).strftime("%Y-%m-%d")

    def fetch(code, start, end, *, fq):
        widened_by = (sample_start - pd.Timestamp(start)).days
        rows = []
        for timestamp in pd.date_range(dates[0], dates[-1] + pd.Timedelta(days=1)):
            day = timestamp.strftime("%Y-%m-%d")
            missing = day == days[-1] and (recover_after is None or widened_by < recover_after)
            if start <= day <= end and not missing:
                price = 9 if repriced and day < days[-1] else 10
                rows.append({"trade_date": timestamp, **dict.fromkeys(fields, price), "volume": 100, "source": "test"})
        return pd.DataFrame(rows)

    source = Mock()
    source.get_daily_kline.side_effect = fetch
    service = CollectorService(source)
    if recover_after is None:
        with pytest.raises(ValueError, match=f"日期不完整.*{days[-1]}"):
            service.refresh_qfq("sh600000")
        conn.rollback.assert_called_once()
        assert cursor.execute.call_count == 2
    else:
        assert service.refresh_qfq("sh600000") == (len(days) if repriced else 1)
        conn.commit.assert_called_once()
        values = cursor.executemany.call_args.args[1][0]
        assert values[5] == (days[0] if repriced else days[-1])
        assert values[3] == Decimal("9.0000" if repriced else "10.0000")
        assert "UPDATE stock_daily_kline SET qfq_open=" in cursor.executemany.call_args.args[0]
    ranges = [call.args[1:3] for call in source.get_daily_kline.call_args_list]
    expected_ranges = [
        ((sample_start - pd.Timedelta(days=offset)).strftime("%Y-%m-%d"), short_end)
        for offset in (0, 7, 15, 30) if recover_after is None or offset <= recover_after
    ]
    if repriced:
        expected_ranges.append((days[0], short_end))
    assert ranges == expected_ranges

import pandas as pd

from app.strategy.strategies.extreme_value import ExtremeValueStrategy


def test_extreme_value_tracks_events_and_final_values() -> None:
    kline = pd.DataFrame([
        {"trade_date": "2024-01-01", "open": 10, "high": 11, "low": 9, "close": 10},
        {"trade_date": "2024-01-02", "open": 8, "high": 9, "low": 7, "close": 8},
        {"trade_date": "2024-01-03", "open": 15, "high": 22, "low": 14, "close": 20},
        {"trade_date": "2024-01-04", "open": 13, "high": 16, "low": 13, "close": 14},
        {"trade_date": "2024-01-05", "open": 7, "high": 8, "low": 6, "close": 7},
        {"trade_date": "2024-01-06", "open": 25, "high": 25, "low": 20, "close": 24},
    ])

    result = ExtremeValueStrategy().analyze(kline, {"code": "sz000001"})

    assert result.metrics["initialize_event"]["date"] == "2024-01-03"
    assert result.metrics["warning_event"]["date"] == "2024-01-04"
    assert result.metrics["final_low"] == {"date": "2024-01-05", "close": 7.0, "price": 6.0}
    assert result.metrics["final_high"] == {"date": "2024-01-06", "price": 25.0}

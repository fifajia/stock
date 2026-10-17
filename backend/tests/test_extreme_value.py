from unittest.mock import MagicMock, patch
from unittest import TestCase

import pandas as pd

from app.api.strategy import _serialize
from app.strategy.strategies.extreme_value import ExtremeValueStrategy, parse_config


def history():
    rows = [
        (10, 11, 9, 10),
        (8, 9, 7, 8),
        (15, 16, 14, 15),
        (18, 20, 15, 18),
        (13, 14, 12, 13),
        (7, 8, 6, 7),
        (8, 9, 7, 8),
        (5, 5, 4, 5),
        (5, 5, 4, 5),
    ]
    return pd.DataFrame([
        dict(trade_date=f"2024-01-{index:02d}", open=values[0], high=values[1],
             low=values[2], close=values[3])
        for index, values in enumerate(rows, 1)
    ])


def test_independent_events_and_cycle_reset():
    records = ExtremeValueStrategy().analyze(history(), {"code": "sh600000"})["records"]
    assert [row["price"] for row in records if row["record_type"] == "initial_low"] == [10, 7]
    assert [row["price"] for row in records if row["record_type"] == "high"] == [16, 20, 6, 9]
    assert [row["trade_date"] for row in records if row["record_type"] == "warning"] == ["2024-01-05", "2024-01-08"]
    reset_day = [row for row in records if row["trade_date"] == "2024-01-06"]
    assert [row["record_type"] for row in reset_day] == ["cycle_reset", "cycle_start", "high", "low"]
    assert all(row["price"] == 6 for row in reset_day)
    assert not any(row["trade_date"] == "2024-01-09" for row in records)
    assert all(row["reason"] and "cycle_no" not in row for row in records)
    assert "70%" in reset_day[0]["reason"]


def test_custom_drop_percent_changes_behavior():
    result = ExtremeValueStrategy().analyze(history(), {"code": "sh600000"},
                                           {"cycle_reset_drop_percent": 30})
    resets = [row for row in result["records"] if row["record_type"] == "cycle_reset"]
    assert resets[0]["trade_date"] == "2024-01-05"


def test_reset_precedes_intraday_new_high_and_warning():
    data = history().iloc[:4].copy()
    data.loc[3, ["high", "low"]] = [100, 4]
    records = ExtremeValueStrategy().analyze(data, {"code": "sh600000"})["records"]
    last = [row for row in records if row["trade_date"] == "2024-01-04"]
    assert [row["record_type"] for row in last] == ["cycle_reset", "cycle_start", "high", "low"]
    assert all(row["price"] == 4 for row in last)


def test_invalid_rows_duplicates_and_unsorted_history():
    data = history().iloc[:3]
    bad = data.iloc[[0]].copy()
    bad["trade_date"] = "2023-12-31"
    bad["close"] = float("inf")
    mixed = pd.concat([data.iloc[::-1], bad, data.iloc[[1]]])
    strategy = ExtremeValueStrategy()
    assert strategy.analyze(mixed, {"code": "sh600000"}) == strategy.analyze(data, {"code": "sh600000"})
    assert strategy.analyze(bad, {"code": "sh600000"})["records"] == []
    assert strategy.analyze(pd.DataFrame(), {"code": "sh600000"})["records"] == []


INVALID_CONFIGS = [
    {"low_update_ratio": 0.3}, {"warning_ratio": 0.65},
    {"initial_high_multiple": 1}, {"initial_high_multiple": True},
    {"warning_drop_percent": 0}, {"warning_drop_percent": 100},
    {"cycle_reset_drop_percent": -1}, {"cycle_reset_drop_percent": 100},
    {"warning_drop_percent": float("nan")}, {"warning_drop_percent": float("inf")},
    {"warning_drop_percent": "35"}, {"warning_drop_percent": None},
]


def test_invalid_config_rejected():
    for config in INVALID_CONFIGS:
        with TestCase().assertRaises(ValueError):
            parse_config(config)


def test_template_values_and_metadata():
    result = _serialize({"strategy_key": "extreme_value", "params": '{"warning_drop_percent": 40}'})
    assert set(result) == {"strategy_key", "strategy_name", "description", "params", "enabled", "updated_at"}
    warning = result["params"]["warning_drop_percent"]
    assert warning["value"] == 40
    assert warning["default"] == 35
    assert set(warning) == {"value", "default", "min", "max", "description"}
    assert result["params"]["cycle_reset_drop_percent"]["value"] == 70


def check_transaction(fail):
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = {"code": "sh600000"}
    if fail:
        cursor.executemany.side_effect = RuntimeError("write failed")
    with patch("app.strategy.strategies.extreme_value.get_connection", return_value=conn):
        if fail:
            with TestCase().assertRaises(RuntimeError):
                ExtremeValueStrategy().calculate_and_save(history(), {"code": "sh600000"})
            conn.rollback.assert_called_once()
            conn.commit.assert_not_called()
        else:
            result = ExtremeValueStrategy().calculate_and_save(history(), {"code": "sh600000"})
            conn.commit.assert_called_once()
            conn.rollback.assert_not_called()
            assert len(cursor.executemany.call_args.args[1]) == len(result["records"])
    assert cursor.execute.call_args_list[0].args[1] == ("sh600000",)
    assert "FOR UPDATE" in cursor.execute.call_args_list[0].args[0]
    assert cursor.execute.call_args_list[1].args == ("DELETE FROM extreme_record WHERE code = %s", ("sh600000",))
    conn.close.assert_called_once()


def test_transaction_replaces_stock_records_and_rolls_back():
    check_transaction(False)
    check_transaction(True)


def load_tests(loader, tests, pattern):
    from unittest import FunctionTestCase, TestSuite

    return TestSuite(FunctionTestCase(function) for name, function in globals().items()
                     if name.startswith("test_") and callable(function))

"""历史回测：区间回撤、逐位进位、周期重置与再买入。"""
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from app.api.strategy import get_extreme_results
from app.api.watchlist import list_watchlist
from app.strategy.strategies.extreme_value import (
    ExtremeValueStrategy, _add_executions, build_display_periods, parse_config, progressive_round,
    range_drawdown, summarize_records,
)


def history(prices, highs=None, lows=None, start="2009-01-05"):
    return pd.DataFrame({"trade_date": pd.bdate_range(start, periods=len(prices)), "open": prices,
                         "close": prices, "high": highs or prices, "low": lows or prices})


def formal_history(prices, **kwargs):
    data = history(prices, **kwargs)
    return data


def analyze(prices, config=None, code="sh600000", **kwargs):
    return ExtremeValueStrategy().analyze(formal_history(prices, **kwargs), {"code": code}, config)["records"]


def cycle_entries(events):
    return [e for e in events if e["record_type"] == "rebuy" and e["reason"] == "初始时间点买入"]



def after_entry(events):
    entries = cycle_entries(events)
    return [e for e in events if e not in entries]


def trades(events):
    return [(event["record_type"], event["price"]) for event in after_entry(events)
            if event["record_type"] in {"warning", "rebuy", "cycle_reset"}]


def test_stage_percentages_use_origin_then_stage_low_and_high():
    events = [{"cycle_no": 1, "record_type": kind, "trade_date": f"2020-01-{day:02d}",
               "price": price, "reason": ""}
              for day, kind, price in [(1, "cycle_start", 40), (2, "low", 35),
                                        (3, "high_start", 100), (3, "high", 100), (4, "low", 60),
                                            (5, "high", 120), (6, "cycle_reset", 50)]]
    result = summarize_records(events, "2020-01-01", "2020-01-05")
    period = result["periods"][0]
    assert period["lows"][0]["reason"] == "—"
    assert period["lows"][0]["drawdown_percent"] is None
    assert period["highs"][0]["reason"] == "涨幅 185.71%（35.00-2020-01-02）"
    assert period["lows"][1]["reason"] == "跌幅 40.00%（100.00-2020-01-03）"
    assert period["highs"][1]["reason"] == "涨幅 100.00%（60.00-2020-01-04）"


def test_first_stage_high_uses_origin_low_for_gain():
    events = [{"cycle_no": 1, "record_type": kind, "trade_date": f"2020-01-{day:02d}",
               "price": price, "reason": ""}
              for day, kind, price in [(1, "cycle_start", 40), (2, "high_start", 100), (2, "high", 100),
                                            (3, "cycle_reset", 50)]]
    period = summarize_records(events, "2020-01-01", "2020-01-02")["periods"][0]
    assert period["highs"][0]["reason"] == "涨幅 150.00%（40.00-2020-01-01）"


@pytest.mark.parametrize("value,places,expected", [
    ("75.45", 0, "76"), ("75.44444", 0, "75"), ("75.44445", 0, "76"),
    ("40.44", 0, "40"), ("40.4445", 0, "41"), ("40.5", 0, "41"),
    ("2.194", 2, "2.19"), ("2.19445", 2, "2.20"), ("40", 0, "40"),
])
def test_progressive_round(value, places, expected):
    assert progressive_round(value, places) == Decimal(expected)


def test_config_defaults_and_validation():
    assert parse_config({})["warning_drop_percent"] == 40
    assert parse_config({})["cycle_reset_drop_percent"] == 75
    for key in ("warning_drop_percent", "cycle_reset_drop_percent", "rebuy_rise_percent_growth"):
        for value in (0, -1, True, "9", float("nan"), float("inf")):
            with pytest.raises(ValueError):
                parse_config({key: value})


def test_range_uses_origin_and_handles_flat_range():
    assert range_drawdown(100, 76, 40) == 40
    assert range_drawdown(100, 100, 40) == 0
    assert range_drawdown(40, 40, 40) is None


def test_warning_requires_multiple_and_strict_rounded_threshold():
    assert trades(analyze([50, 100, 79])) == []
    assert trades(analyze([40, 100, 76])) == []
    assert trades(analyze([40, 100, 75.7])) == [("warning", 75.7)]
    assert trades(analyze([40, 100, 75.7], {"warning_drop_percent": 50})) == []


def test_day_high_and_origin_low_instead_of_closes():
    events = analyze([55, 100, 85], highs=[60, 112, 90], lows=[50, 85, 84])
    assert not any(e["record_type"] == "origin_low" for e in events)
    assert trades(events) == [("warning", 85)]


def test_reset_only_after_multiple_and_next_cycle_waits_for_confirmation():
    events = analyze([10, 20, 11, 22.1, 12.9, 20, 13])
    assert [e["price"] for e in events if e["record_type"] == "cycle_start"] == [10]
    assert not any(e["record_type"] == "origin_low" for e in events)
    assert [e["price"] for e in events if e["record_type"] == "cycle_reset"] == [12.9]


def test_reset_multiple_progressive_boundary():
    for high, expected in ((21.94, 0), (21.9445, 0), (22, 0), (22.1, 1)):
        events = analyze([10, high, 12])
        assert sum(e["record_type"] == "cycle_reset" for e in events) == expected


def test_reset_strict_75_and_custom_threshold():
    assert not any(event["record_type"] == "cycle_reset" for event in analyze([40, 100, 55]))
    assert any(event["record_type"] == "cycle_reset" for event in analyze([40, 100, 54.7]))
    assert not any(event["record_type"] == "cycle_reset" for event in analyze([40, 100, 54.7], {"cycle_reset_drop_percent": 80}))


def test_new_low_sells_and_switches_candidate_without_multiple():
    events = analyze([40, 40, 39])
    assert trades(events) == [("warning", 39)]
    assert not any(e["record_type"] == "origin_low" for e in events)
    assert [e["price"] for e in events if e["record_type"] == "rebuy"] == [40]


def test_reset_day_is_new_origin_and_does_not_duplicate_sell():
    events = analyze([40, 100, 50, 51])
    reset = next(e for e in events if e["record_type"] == "cycle_reset")
    assert sum(e["record_type"] == "warning" and e["trade_date"] == reset["trade_date"] for e in events) == 1
    assert not any(e["record_type"] == "origin_low" for e in events)


@pytest.mark.parametrize("code,previous,below,boundary", [
    ("sh600000", 70, 73.1143, 73.115),
    ("sz300001", 70, 76.2643, 76.265),
    ("sz301001", 70, 76.2643, 76.265),
    ("sh688001", 70, 76.2643, 76.265),
])
def test_rebuy_daily_rounds_to_one_decimal_inclusive(code, previous, below, boundary):
    for close, expected in ((below, False), (boundary, True)):
        events = analyze([40, 100, previous, close], code=code)
        assert any(event["record_type"] == "rebuy" for event in after_entry(events)) == expected


def test_board_config_is_independent_and_beijing_excluded():
    prices = [40, 100, 70, 74]
    config = {"rebuy_rise_percent": 6, "rebuy_rise_percent_growth": 5}
    assert ("rebuy", 74) not in trades(analyze(prices, config, code="sh600000"))
    assert ("rebuy", 74) in trades(analyze(prices, config, code="sz300001"))
    assert not any(kind == "rebuy" for kind, _ in trades(analyze([40, 100, 70, 90], code="bj430047")))


@pytest.mark.parametrize("code,gain", [("sh600000", 1.035), ("sz300001", 1.07)])
def test_two_moderate_gains_in_ten_trading_days(code, gain):
    prices = [40, 100, 70, 70 * gain, 70, 70 * gain]
    events = analyze(prices, code=code)
    buys = [event for event in after_entry(events) if event["record_type"] == "rebuy"]
    assert len(buys) == 1 and "2次" in buys[0]["reason"]
    assert buys[0]["trade_date"] == "2009-01-12"


def test_moderate_window_expires():
    prices = [40, 100, 70, 72.45] + [70] * 9 + [72.45]
    assert not any(event["record_type"] == "rebuy" for event in after_entry(analyze(prices)))
    prices = [40, 100, 70, 72.45] + [70] * 8 + [72.45]
    assert any(event["record_type"] == "rebuy" for event in after_entry(analyze(prices)))


def test_floor_is_low_from_high_day_to_rebuy_day_and_strict():
    events = analyze([40, 100, 70, 74, 73, 72], lows=[40, 65, 68, 69, 65, 64])
    assert trades(events) == [("warning", 70), ("rebuy", 74), ("warning", 72)]
    assert "65.00-2009-01-06" in next(event["reason"] for event in reversed(events) if event["record_type"] == "warning")


def test_new_high_after_rebuy_disables_floor_and_uses_new_line():
    events = analyze([40, 100, 70, 74, 110, 83], lows=[40, 65, 68, 69, 64, 80])
    assert trades(events) == [("warning", 70), ("rebuy", 74)]
    events = analyze([40, 100, 70, 74, 110, 78], lows=[40, 65, 68, 69, 64, 77])
    assert trades(events)[-1] == ("warning", 78)
    assert "止损阈值" in next(event["reason"] for event in reversed(events) if event["record_type"] == "warning")


def test_no_future_data_changes_historical_signals():
    prices = [40, 100, 70, 74, 65, 69, 120, 80, 85, 50, 60]
    full = analyze(prices)
    for end in range(2, len(prices)):
        before = analyze(prices[:end])
        last_date = str(history(prices[:end])["trade_date"].iloc[-1].date())
        assert trades(before) == trades([event for event in full if event["trade_date"] <= last_date])


def test_start_filters_pre_2009_and_persistence_includes_latest_day():
    data = history([30, 40, 100, 101, 50], start="2008-12-31")
    strategy = ExtremeValueStrategy()
    result = strategy.analyze(data, {})
    assert result["records"][0]["trade_date"] == "2009-01-01"
    assert next(e for e in result["records"] if e["record_type"] == "cycle_start")["price"] == 40


def test_stage_lows_require_25_percent_and_do_not_split_cycles():
    for prices, expected in (([40, 100, 76, 120], []), ([40, 100, 75, 120], [75]),
                             ([40, 100, 70, 90, 110, 80], [70, 80])):
        events = analyze(prices)
        assert [event["price"] for event in events if event["record_type"] == "low"] == expected
        assert {event["cycle_no"] for event in events} == {1}


def test_below_multiple_disables_both_drawdown_rules():
    events = analyze([50, 100, 62.5, 62.2, 65])
    assert not any(e["record_type"] == "origin_low" for e in events)
    assert not any(e["record_type"] == "cycle_reset" for e in events)
    assert trades(events) == []


def test_first_two_days_buy_initially_without_false_reset():
    events = analyze([38.545, 39.945], highs=[40.17, 40.67], lows=[38.395, 38.57], start="2019-01-02")
    assert not any(e["record_type"] in {"cycle_reset", "warning"} for e in events)
    assert [(e["trade_date"],e["price"]) for e in events if e["record_type"] == "rebuy"] == [("2019-01-02",38.545)]


def test_initial_buy_then_new_lows_sell_once_and_wait_for_rule5():
    events = analyze([50, 49, 48, 49, 50])
    assert not any(e["record_type"] == "origin_low" for e in events)
    assert [e["price"] for e in events if e["record_type"] == "warning"] == [49]
    assert [e["price"] for e in events if e["record_type"] == "rebuy"] == [50]


def test_consecutive_new_lows_reset_origins_without_repeated_sells():
    events = analyze([40,39,38,37,45])
    assert not any(e["record_type"] == "origin_low" for e in events)
    assert [e["price"] for e in events if e["record_type"] == "warning"] == [39]
    assert [e["price"] for e in events if e["record_type"] == "rebuy"] == [40,45]


def test_empty_position_survives_reset_and_waits_for_rebuy():
    events = analyze([40,100,70,50,49,48,60,55])
    signals = [(e["record_type"],e["price"]) for e in after_entry(events) if e["record_type"] in {"warning","rebuy"}]
    assert signals == [("warning",70),("rebuy",60),("warning",55)]
    assert not any(e["record_type"] == "warning" and e["price"] in {50,49,48} for e in events)


def test_moderate_gain_window_survives_reset_without_multiple():
    events = analyze([40,100,70,72.45,50,51.75])
    buys = [e for e in after_entry(events) if e["record_type"] == "rebuy"]
    assert [e["price"] for e in buys] == [51.75]
    assert "2次" in buys[0]["reason"]


def test_period_is_visible_after_confirmation_and_counts_only_after_completion():
    data = history([40, 80, 39, 38, 39, 84, 48])
    strategy = ExtremeValueStrategy()
    pending = strategy.analyze(data.iloc[:-2], {})["records"]
    assert summarize_records(pending, "2009-01-05", "2009-01-09")["periods"] == []
    assert not any(e["record_type"] == "origin_low" for e in pending)
    active = strategy.analyze(data.iloc[:-1], {})["records"]
    active_summary = summarize_records(active, "2009-01-05", "2009-01-12")
    assert active_summary["completed_count"] == 0
    current, = active_summary["periods"]
    assert (current["status"], current["start_date"], current["end_date"]) == ("current", "2009-01-08", None)
    assert current["high_start"]["price"] == 84
    assert current["cycle_high"]["price"] == 84
    assert "cycle_reset" not in current
    events = strategy.analyze(data, {})["records"]
    summary = summarize_records(events, "2009-01-05", "2009-01-13")
    assert summary["completed_count"] == 1
    period, = summary["periods"]
    assert period["start_date"] == "2009-01-08"
    assert period["origin"]["price"] == 38
    activation, = [e for e in events if e["record_type"] == "high_start"]
    assert (activation["trade_date"], activation["price"]) == ("2009-01-12", 84)


def test_75_reset_while_holding_emits_one_sell_and_does_not_rearm():
    events = analyze([40, 100, 50, 51, 50], {"warning_drop_percent": 90})
    signals = [(event["record_type"], event["price"]) for event in after_entry(events) if event["record_type"] in {"warning", "rebuy"}]
    assert signals == [("warning", 50)]
    assert sum(event["record_type"] == "cycle_reset" for event in events) == 1


def test_summary_and_qfq_display_use_range_origin():
    data = formal_history([40, 100, 70, 74, 50])
    events = ExtremeValueStrategy().analyze(data, {"code": "sh600000"})["records"]
    for event_id, event in enumerate(events):
        event["id"] = event_id
    closes = [{**row, "trade_date": str(row["trade_date"].date())} for row in data.to_dict("records")]
    result = summarize_records(events, "2009-01-05", "2009-01-09", closes)
    assert result["periods"][0]["lows"][0]["drawdown_percent"] == 50
    display = [{**row, "close": row["close"] / 10, "low": row["low"] / 10, "high": row["high"] / 10} for row in closes]
    periods = build_display_periods(result, display, {})
    assert periods[0]["cycle_start"]["price"] == 4
    assert "参考价 7.60" in periods[0]["warnings"][0]["display_reason"]
    assert periods[0]["current_drawdown_percent"] is None
    assert build_display_periods(result, display[:-1], {}) == []


def test_save_rolls_back_and_does_not_generate_reminders():
    for fail in (False, True):
        conn = MagicMock()
        cursor = conn.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = {"code": "sh600000"}
        if fail:
            cursor.executemany.side_effect = RuntimeError("write failed")
        with patch("app.strategy.strategies.extreme_value.get_connection", return_value=conn):
            if fail:
                with pytest.raises(RuntimeError):
                    ExtremeValueStrategy().calculate_and_save(history([40, 100, 70]), {"code": "sh600000"})
                conn.rollback.assert_called_once()
                conn.commit.assert_not_called()
            else:
                ExtremeValueStrategy().calculate_and_save(history([40, 100, 70]), {"code": "sh600000"})
                conn.commit.assert_called_once()
            assert all("reminder_operation" not in call.args[0] for call in cursor.execute.call_args_list)
            conn.close.assert_called_once()


def test_watchlist_range_drawdown():
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = [{"has_pending_reminder": 0, "last_close": 76, "latest_high_price": 100,
                                    "cycle_origin_price": 40, "high_active": 1, "display_last_close": 7.6, "display_high_price": 10,
                                    "initial_amount": None, "initial_qty": None, "strategy_cash": None, "strategy_position": None}]
    with patch("app.api.watchlist.get_connection", return_value=conn):
        assert list_watchlist()[0]["drawdown_percent"] == 40


def test_results_include_latest_close_without_saved_event():
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchall.side_effect = [[{"trade_date": "2020-01-01", "close": 39}], [], []]
    with patch("app.api.strategy.get_connection", return_value=conn):
        result = get_extreme_results("sz399006")
    assert result["last_close"] == 39
    assert result["records"] == []


def test_initial_position_can_sell_next_day_without_wait():
    data = formal_history([40, 100], highs=[40, 100], lows=[40, 65], start="2020-01-02")
    data.loc[data.index[-1], "close"] = 70
    events = ExtremeValueStrategy().analyze(data, {})["records"]
    assert [(event["record_type"], event["price"]) for event in after_entry(events)
            if event["record_type"] in {"warning", "rebuy"}] == [("warning", 70)]
    assert next(event for event in events if event["record_type"] == "warning")["trade_date"] == "2020-01-03"


def test_rebuy_on_rule5_after_new_low_without_breakthrough():
    events = analyze([40,39,40.8])
    assert [e["price"] for e in events if e["record_type"] == "rebuy"] == [40,40.8]
    assert [e["price"] for e in events if e["record_type"] == "high_start"] == []


def test_75_reset_can_close_position_before_20_days():
    events = ExtremeValueStrategy().analyze(formal_history([40, 100, 50], start="2020-01-02"),
                                          {}, {"warning_drop_percent": 90})["records"]
    sells = [event for event in events if event["record_type"] == "warning"]
    assert len(sells) == 1 and "持仓清仓" in sells[0]["reason"]


def test_below_multiple_trades_through_long_history():
    events = analyze([40,80]+[60]*25+[39,40,38,39,37])
    assert not any(e["record_type"] == "origin_low" for e in events)
    assert [e["price"] for e in events if e["record_type"] == "warning"] == [39]
    assert [e["price"] for e in events if e["record_type"] == "rebuy"] == [40]


def test_rounded_equal_220_does_not_confirm_formal_period_or_generate_buy():
    events = analyze([40, 88, 48])
    assert not any(e["record_type"] in {"cycle_start", "high_start", "cycle_reset"} for e in events)
    assert [e["price"] for e in events if e["record_type"] == "rebuy"] == [40]
    assert [e["price"] for e in events if e["record_type"] == "warning"] == []


def test_new_origin_ignores_old_peak_and_rebuy_floor():
    events = analyze([40,100,70,50,49,51.5,52])
    assert [e["price"] for e in events if e["record_type"] == "high_start"] == [100]
    assert [e["price"] for e in events if e["record_type"] == "rebuy"] == [40,51.5]
    assert [e["price"] for e in events if e["record_type"] == "warning"] == [70]


def test_drawdown_waits_for_new_origin_high_after_reset_and_rebuy():
    events = analyze([40, 100, 50, 55, 59, 53])
    assert trades(events) == [("cycle_reset", 50), ("warning", 50), ("rebuy", 55)]


def test_display_has_no_period_without_multiple():
    data = formal_history([40,80,60,39,70,50],start="2020-01-02")
    events = ExtremeValueStrategy().analyze(data,{})["records"]
    for event_id,event in enumerate(events):event["id"]=event_id
    rows=[{**r,"trade_date":str(r["trade_date"].date())} for r in data.to_dict("records")]
    summary=summarize_records(events,rows[0]["trade_date"],rows[-1]["trade_date"],rows)
    display=build_display_periods(summary,rows,{})
    assert summary["periods"] == display == []
    assert not any(e["record_type"] == "origin_low" for e in summary["records"])
    assert [e["price"] for e in summary["records"] if e["record_type"] == "warning"] == [39, 50]


def test_only_initial_buy_is_automatic_and_multiple_is_not_buy_signal():
    events=analyze([40,100,50,49,70,48,60,110,70])
    buys=[e for e in events if e["record_type"] == "rebuy"]
    assert [e["price"] for e in buys] == [40,70,60]
    assert not any(e["price"] == 110 for e in buys)
    assert len([e for e in events if e["record_type"] == "cycle_start"]) == 2


def test_new_origin_can_rebuy_on_close_if_already_empty():
    # 已空仓，当天盘中创新低，但收盘满足规则5；日线只给收盘B，不推断盘中交易顺序。
    events = analyze([40, 90, 60, 64], highs=[40, 90, 60, 65], lows=[40, 90, 60, 39])
    buys = [e for e in events if e["record_type"] == "rebuy"]
    assert [e["price"] for e in buys] == [40, 64]
    assert buys[-1]["cycle_no"] == 1
    assert [e["price"] for e in events if e["record_type"] == "warning"] == [60]


def test_initial_buy_uses_close_and_initial_floor_uses_daily_low():
    events = analyze([42, 41], highs=[45, 44], lows=[40, 39])
    assert [e["price"] for e in events if e["record_type"] == "rebuy"] == [42]
    assert not any(e["record_type"] == "origin_low" for e in events)
    assert [e["price"] for e in events if e["record_type"] == "warning"] == [41]


def test_cycle_saves_only_final_daily_high_and_four_cycle_events():
    events = analyze([40, 80, 90, 90, 50], highs=[40, 89, 110, 110, 90])
    cycle_events = [e for e in events if e["record_type"] not in {"rebuy", "warning", "high", "low"}]
    assert [(e["record_type"], e["price"], e["trade_date"]) for e in cycle_events] == [
        ("cycle_start", 40, "2009-01-05"),
        ("high_start", 89, "2009-01-06"),
        ("cycle_high", 110, "2009-01-07"),
        ("cycle_reset", 50, "2009-01-09"),
    ]


def test_rebuy_uses_accumulated_cash_when_last_sale_cannot_buy_one_lot():
    dates = [f"2020-01-{day:02d}" for day in range(1, 8)]
    opens = [Decimal(price) for price in ("1", "1", "1", "6.25", "2", "8", "1")]
    records = [
        {"trade_date": day, "record_type": kind}
        for day, kind in zip(dates, ("rebuy", "warning", "rebuy", "warning", "rebuy"))
    ]
    _add_executions(records, dates, opens)

    assert records[2]["cash_after"] == 375
    assert records[3]["trade_amount"] == 200
    assert records[3]["cash_after"] == 575
    assert "execution_date" not in records[4]
    opens[5] = Decimal("5")
    records = [{"trade_date": e["trade_date"], "record_type": e["record_type"]} for e in records]
    _add_executions(records, dates, opens)
    assert records[4]["trade_qty"] == 100
    assert records[4]["cash_after"] == 75

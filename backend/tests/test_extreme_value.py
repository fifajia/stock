"""收盘大区间、确认时间、因果提示及保存事务回归测试。"""
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd

from app.api.strategy import get_extreme_results
from app.strategy.strategies.extreme_value import ExtremeValueStrategy, build_display_periods, parse_config, summarize_records


def history(prices):
    return pd.DataFrame({"trade_date": pd.date_range("2020-01-01", periods=len(prices)), "close": prices})


def analyze(prices, config=None):
    return ExtremeValueStrategy()._analyze_region(history(prices), {"code": "sz399006"}, config)["records"]


def summary(records):
    return summarize_records(records, "2020-01-01", "2020-12-31",
                             [{"trade_date": e["trade_date"], "close": e["price"]} for e in records])


class ExtremeValueTests(unittest.TestCase):
    def test_rebuy_threshold_depends_on_stock_board(self):
        strategy = ExtremeValueStrategy()
        for code in ("sh600000", "sh601001", "sh603236", "sh605001", "sz000001", "sz001001", "sz002001", "sz003001",
                     "sz300001", "sz301001", "sh688001", "sh689009", "sz399006", "bj430047"):
            expected = [70] if code.startswith(("sz30", "sh68")) else [63]
            for for_storage in (False, True):
                with self.subTest(code=code, for_storage=for_storage):
                    result = strategy.analyze(history([40, 100, 65, 60, 63, 70]), {"code": code}, for_storage=for_storage)
                    self.assertEqual([event["price"] for event in result["records"] if event["record_type"] == "rebuy"], expected)

    def test_board_rebuy_thresholds_are_independent_and_strict(self):
        strategy = ExtremeValueStrategy()
        for config, thresholds in (({}, (4.5, 9)),
                                   ({"rebuy_rise_percent": 6, "rebuy_rise_percent_growth": 12}, (6, 12))):
            for code, threshold in zip(("sh600000", "sz300001", "sz301001", "sh688001", "sh689009"),
                                       (thresholds[0], *([thresholds[1]] * 4))):
                boundary = 50 + threshold / 2
                for close, expected in ((boundary - 0.0001, False), (boundary, False), (boundary + 0.0001, True)):
                    with self.subTest(code=code, threshold=threshold, close=close):
                        result = strategy.analyze(history([40, 100, 65, 50, close]), {"code": code}, config)
                        self.assertEqual(any(event["record_type"] == "rebuy" for event in result["records"]), expected)

    def test_board_rebuy_config_defaults_and_validation(self):
        self.assertEqual(parse_config({})["rebuy_rise_percent"], 4.5)
        self.assertEqual(parse_config({})["rebuy_rise_percent_growth"], 9)
        for key in ("rebuy_rise_percent", "rebuy_rise_percent_growth"):
            for value in (0, -1, True, None, "9", float("nan"), float("inf")):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    parse_config({key: value})

    def test_major_highs_confirm_at_boundary_and_keep_first_equal(self):
        events = analyze([100, 100, 75, 110, 120, 90])
        highs = [e for e in events if e["record_type"] == "high"]
        self.assertEqual([(e["price"], e["trade_date"]) for e in highs],
                         [(100, "2020-01-01"), (120, "2020-01-05")])
        periods = summary(events)["periods"]
        self.assertEqual(len(periods), 1)
        self.assertEqual(periods[0]["status"], "current")
        self.assertEqual(periods[0]["high"]["price"], 120)
        self.assertEqual([e["price"] for e in periods[0]["highs"]], [100,120])

    def test_smaller_rebounds_do_not_create_major_highs(self):
        events = analyze([100, 75, 95, 70, 90, 65])
        self.assertEqual([e["price"] for e in events if e["record_type"] == "high"], [100])

    def test_current_endpoint_without_drawdown_is_provisional(self):
        events = analyze([100, 75, 125, 130])
        periods = summary(events)["periods"]
        self.assertEqual(periods[0]["high"]["record_type"], "high")
        self.assertNotIn("confirmed_date", periods[0]["high"])
        self.assertEqual(len(periods), 1)
        self.assertEqual(summary(events)["completed_count"], 0)

    def test_multiple_lows_and_drawdown_use_interval_start(self):
        events = analyze([100, 70, 90, 60, 80, 59, 75, 110, 82.5])
        period = summary(events)["periods"][-1]
        self.assertEqual([e["price"] for e in period["lows"]], [70, 60, 59, 82.5])
        self.assertEqual([round(e["drawdown_percent"], 2) for e in period["lows"]], [30, 40, 41, 25])
        self.assertEqual(period["low"]["price"], 59)
        self.assertNotIn("max_drawdown", period)

    def test_small_pullback_does_not_create_extra_low(self):
        events = analyze([100, 70, 90, 85, 110, 82.5])
        self.assertEqual([e["price"] for e in events if e["record_type"] == "low"], [70,82.5])

    def test_interval_minimum_is_low_without_rebound(self):
        events = analyze([100, 75, 70, 80])
        period = summary(events)["periods"][0]
        self.assertEqual([e["price"] for e in period["lows"]], [70])
        self.assertTrue(period["lows"][0]["is_cycle_minimum"])
        self.assertFalse(any(e["record_type"] == "minimum" for e in events))
        self.assertEqual(period["low"]["price"], 70)

    def test_no_low_without_required_drawdown(self):
        for prices in ([100], [100, 100, 100], [100, 110, 120], [100, 99],
                       [100, 75.01, 80], [100, 95, 120], [100, 75, 130]):
            with self.subTest(prices=prices):
                events = analyze(prices)
                high_days = {event["trade_date"] for event in events if event["record_type"] == "high"}
                lows = [event for event in events if event["record_type"] == "low"]
                self.assertTrue(all(event["trade_date"] not in high_days for event in lows))
                if prices == [100, 75, 130]:
                    self.assertEqual([event["price"] for event in lows], [75])
                else:
                    self.assertEqual(lows, [])
                    self.assertIsNone(summary(events)["periods"][0]["low"])

    def test_low_requires_drawdown_before_rebound_confirmation(self):
        events = analyze([100, 95, 119, 89.25, 111.5625])
        lows = [event for event in events if event["record_type"] == "low"]
        self.assertEqual([event["price"] for event in lows], [89.25])
        self.assertIn("后续收盘反弹达到25%确认", lows[0]["reason"])

    def test_low_threshold_uses_config_and_includes_boundary(self):
        for threshold, floor in ((25, 75), (40, 60)):
            for price, expected in ((floor, [floor]), (floor + 0.01, [])):
                with self.subTest(threshold=threshold, price=price):
                    events = analyze([100, price], {"interval_percent": threshold})
                    self.assertEqual([event["price"] for event in events if event["record_type"] == "low"], expected)

    def test_next_low_requires_new_drawdown_and_can_be_higher(self):
        events = analyze([100, 70, 99, 74.26, 93, 74.25, 92.8125])
        lows = [event for event in events if event["record_type"] == "low"]
        self.assertEqual([(event["trade_date"], event["price"]) for event in lows],
                         [("2020-01-02", 70), ("2020-01-06", 74.25)])

    def test_latest_high_has_no_low_in_storage_or_display(self):
        data = pd.DataFrame({"trade_date": ["2024-02-02", "2026-10-21", "2026-10-30",
                                           "2026-11-30", "2026-12-01"],
                             "close": [22.34, 83.72, 60.30, 94.22, 94.50]})
        strategy = ExtremeValueStrategy()
        saved = strategy.analyze(data, {"code": "sh603236"}, {"initial_high_multiple": 2}, for_storage=True)
        for event_id, event in enumerate(saved["records"], 1):
            event["id"] = event_id
        closes = data.to_dict("records")
        result = summarize_records(saved["records"], "2024-02-02", "2026-12-01", closes)
        display = build_display_periods(result, closes, {"initial_high_multiple": 2})
        for records, last_high_day in ((saved["records"], "2026-11-30"),
                                       (display[0]["records"], "2026-12-01")):
            with self.subTest(last_high_day=last_high_day):
                self.assertEqual([event["trade_date"] for event in records if event["record_type"] == "high"][-1], last_high_day)
                self.assertEqual([(event["trade_date"], event["price"]) for event in records if event["record_type"] == "low"],
                                 [("2026-10-30", 60.30)])

    def test_ohlc_wicks_do_not_affect_close_calculation(self):
        data = history([100, 75, 110, 82.5])
        expected = ExtremeValueStrategy()._analyze_region(data, {"code": "sz399006"})
        data["high"] = 100000
        data["low"] = 0
        self.assertEqual(ExtremeValueStrategy()._analyze_region(data, {"code": "sz399006"}), expected)

    def test_warning_is_independent_of_confirmation_and_uses_closing_high(self):
        events = analyze([100, 75, 65, 64, 70, 65])
        warnings = [e for e in events if e["record_type"] == "warning"]
        self.assertEqual([e["trade_date"] for e in warnings], ["2020-01-03"])
        self.assertTrue(all("基准最高收盘价 100" in e["reason"] for e in warnings))
        self.assertEqual([e["price"] for e in events if e["record_type"] == "rebuy"], [70])
        other = analyze([100, 75, 65, 64, 70, 65], {"interval_percent": 40})
        self.assertEqual([(e["trade_date"],e["price"]) for e in warnings],
                         [(e["trade_date"],e["price"]) for e in other if e["record_type"] == "warning"])

    def test_warning_requires_rebuy_before_another_sell_in_same_cycle(self):
        strategy = ExtremeValueStrategy()
        prices = [100, 75, 65, 66, 64, 66, 65]
        result = strategy._analyze_region(history(prices), {"code": "sz399006"})
        warnings = [e["trade_date"] for e in result["records"] if e["record_type"] == "warning"]
        self.assertEqual(warnings, ["2020-01-03"])
        self.assertFalse(result["last_day_triggered"])

    def test_new_high_does_not_reenable_warning_without_rebuy(self):
        events = analyze([100, 75, 65, 66, 100, 101, 65], {"rebuy_rise_percent": 60})
        warnings = [e["trade_date"] for e in events if e["record_type"] == "warning"]
        self.assertEqual(warnings, ["2020-01-03"])

    def test_rebuy_sells_below_locked_low_and_restarts_observation(self):
        prices = [100, 65, 60, 64, 68, 65, 62, 60, 59, 58, 61, 58, 57]
        events = analyze(prices)
        trades = [event for event in events if event["record_type"] in ("warning", "rebuy")]
        self.assertEqual(
            [(event["trade_date"], event["record_type"], event["price"]) for event in trades],
            [("2020-01-02", "warning", 65), ("2020-01-04", "rebuy", 64),
             ("2020-01-09", "warning", 59), ("2020-01-11", "rebuy", 61),
             ("2020-01-13", "warning", 57)],
        )
        closes = [{"trade_date": f"2020-01-{day:02d}", "close": price} for day, price in enumerate(prices, 1)]
        records = summarize_records(events, "2020-01-01", "2020-01-13", closes)["records"]
        reasons = [event["reason"] for event in records if event["record_type"] in ("warning", "rebuy")]
        self.assertEqual(reasons, ["跌破35%警戒线", "当日涨幅 6.67%", "跌破前期低点（60.00-2020-01-03）",
                                   "当日涨幅 5.17%", "跌破前期低点（58.00-2020-01-10）"])

    def test_warning_line_rearms_after_new_high_following_rebuy(self):
        prices = [100, 65, 60, 64, 120, 130, 90, 84.5]
        result = ExtremeValueStrategy()._analyze_region(history(prices), {"code": "sz399006"})
        warnings = [event for event in result["records"] if event["record_type"] == "warning"]
        self.assertEqual([event["trade_date"] for event in warnings], ["2020-01-02", "2020-01-08"])
        self.assertIn("基准最高收盘价 130", warnings[-1]["reason"])
        self.assertTrue(result["last_day_triggered"])

    def test_rebuy_uses_sell_day_as_low_and_requires_gain_above_threshold(self):
        events = analyze([400, 200, 209, 220, 390, 260, 200, 199])
        trades = [event for event in events if event["record_type"] in ("warning", "rebuy")]
        self.assertEqual(
            [(event["trade_date"], event["record_type"], event["price"]) for event in trades],
            [("2020-01-02", "warning", 200), ("2020-01-04", "rebuy", 220),
             ("2020-01-08", "warning", 199)],
        )

    def test_trading_signals_do_not_depend_on_future_peaks(self):
        prices = [100, 65, 70, 60, 64, 120, 130, 80, 85]
        for end in range(2, len(prices)):
            prior = [(e["trade_date"], e["record_type"], e["price"]) for e in analyze(prices[:end])
                     if e["record_type"] in ("warning", "rebuy")]
            after = [(e["trade_date"], e["record_type"], e["price"]) for e in analyze(prices)
                     if e["record_type"] in ("warning", "rebuy") and e["trade_date"] <= f"2020-01-{end:02d}"]
            self.assertEqual(prior, after)

    def test_initial_observation_and_invalid_rows(self):
        self.assertEqual(summary(analyze([100, 110, 120]))["periods"][-1]["status"], "current")
        data = history([100, float("nan"), 75])
        result = ExtremeValueStrategy()._analyze_region(data, {"code": "x"})
        self.assertEqual(next(e for e in result["records"] if e["record_type"] == "high")["trade_date"], "2020-01-01")
        self.assertEqual(ExtremeValueStrategy().analyze(pd.DataFrame(), {})["records"], [])

    def test_parameters(self):
        self.assertEqual(parse_config({})["interval_percent"], 25)
        for config in ({"interval_percent": 0}, {"interval_percent": 100}, {"interval_percent": True},
                       {"interval_percent": float("nan")}, {"initial_high_multiple": 1}):
            with self.assertRaises(ValueError):
                parse_config(config)

    def test_rebound_and_drawdown_are_derived_without_schema_fields(self):
        prices = [100, 70, 90, 60, 80, 59, 75, 110, 82.5]
        events = analyze(prices)
        closes = history(prices).to_dict("records")
        for row in closes:
            row["trade_date"] = row["trade_date"].strftime("%Y-%m-%d")
        result = summarize_records(events, "2020-01-01", "2020-01-09", closes)
        low = result["periods"][-1]["lows"][0]
        self.assertAlmostEqual(low["drawdown_percent"], 30)
        self.assertEqual(low["reason"], "跌幅 30.00%（100.00-2020-01-01）")
        first_high, second_high = result["periods"][-1]["highs"]
        self.assertEqual(first_high["reason"], "—")
        self.assertEqual(second_high["reason"], "涨幅 86.44%（59.00-2020-01-06）")
        self.assertAlmostEqual(low["rebound_percent"], (90 / 70 - 1) * 100)
        self.assertNotIn("confirmed_date", low)
        self.assertNotIn("baseline_high", low)

    def test_outer_cycle_initial_origin_and_resets(self):
        prices = [50, 40, 88, 100, 75, 30, 40, 60, 45]
        events = ExtremeValueStrategy().analyze(history(prices), {"code":"x"})["records"]
        self.assertEqual([(e["trade_date"],e["price"]) for e in events if e["record_type"]=="initial_low"], [("2020-01-02",40)])
        self.assertEqual([e["price"] for e in events if e["record_type"]=="cycle_start"], [88,30])
        self.assertEqual([e["price"] for e in events if e["record_type"]=="cycle_reset"], [30])
        self.assertNotIn("current_high", {e["record_type"] for e in events})
        highs=[e["price"] for e in events if e["record_type"]=="high"]
        self.assertEqual(highs,[100,60])
        periods=summary(events)["periods"]
        self.assertEqual(max(p["number"] for p in periods),2)
        first_cycle = next(period for period in periods if period["number"] == 1)
        self.assertEqual(first_cycle["cycle_start"]["reason"], "初始点 40 点上涨至 2.2倍")
        self.assertFalse(any(e["record_type"]=="warning" and e["trade_date"]=="2020-01-06" for e in events))

    def test_no_low_before_first_high(self):
        events = ExtremeValueStrategy().analyze(history([40, 90, 72, 120, 89]), {"code": "x"})["records"]
        period = summary(events)["periods"][0]
        self.assertEqual([low["trade_date"] for low in period["lows"]], ["2020-01-05"])
        self.assertEqual(period["highs"][0]["reason"], "—")

    def test_no_trading_before_initial_multiple(self):
        events=ExtremeValueStrategy().analyze(history([100,60,80,50]),{})["records"]
        self.assertEqual([e["record_type"] for e in events],["initial_low"])
        self.assertEqual(events[0]["price"],50)

    def test_confirmed_interval_minimum_is_saved_once(self):
        events = analyze([100, 70, 90, 110, 80])
        lows = [e for e in events if e["record_type"] == "low" and e["cycle_no"] == 1]
        self.assertEqual(len(lows), 2)
        self.assertEqual(lows[0]["price"], 70)
        self.assertEqual(lows[0]["is_latest_extreme"], 1)
        self.assertIn("同时为区间最低", lows[0]["reason"])

    def test_equal_minimum_keeps_first_and_cycle_minimum_is_derived(self):
        events = ExtremeValueStrategy().analyze(history([40, 100, 70, 70, 90, 110, 80]), {})["records"]
        result = summary(events)
        lows = [e for e in result["records"] if e["record_type"] == "low"]
        lowest = next(e for e in lows if e["price"] == 70)
        self.assertEqual(lowest["trade_date"], "2020-01-03")
        self.assertTrue(lowest["is_cycle_minimum"])
        self.assertEqual(sum(e["is_cycle_minimum"] for e in lows), 1)
        self.assertTrue(all(e["record_type"] != "minimum" for e in events))

    def test_stage_extremes_never_split_cycle(self):
        prices = [40, 100, 70, 90, 110, 80, 105, 130, 95]
        events = ExtremeValueStrategy().analyze(history(prices), {})["records"]
        self.assertEqual({e["cycle_no"] for e in events}, {0,1})
        result = summary(events)
        self.assertEqual(result["completed_count"], 0)
        period = result["periods"][0]
        self.assertEqual(period["start_date"], "2020-01-02")
        self.assertEqual([e["price"] for e in period["highs"]], [100,110,130])
        self.assertEqual(period["high"]["price"], 130)
        self.assertEqual(period["low"]["price"], 70)
        self.assertAlmostEqual(period["lows"][0]["drawdown_percent"], 30)
        self.assertTrue(all(e["cycle_no"]==1 for e in period["records"]))

    def test_reset_is_only_completed_cycle_and_excludes_trigger_price(self):
        prices=[40,100,70,90,30,60,45]
        events=ExtremeValueStrategy().analyze(history(prices), {})["records"]
        result=summary(events)
        self.assertEqual(result["completed_count"],1)
        previous=next(p for p in result["periods"] if p["number"]==1)
        current=next(p for p in result["periods"] if p["number"]==2)
        self.assertEqual(previous["end_date"],"2020-01-05")
        self.assertEqual(current["start_date"],"2020-01-05")
        self.assertEqual(previous["low"]["price"],70)
        self.assertEqual(current["low"]["price"],45)

    def test_persistence_rolls_back_and_saves_metadata(self):
        for fail in (False, True):
            conn = MagicMock()
            cursor = conn.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = {"code": "sz399006"}
            if fail:
                cursor.executemany.side_effect = RuntimeError("write failed")
            with patch("app.strategy.strategies.extreme_value.get_connection", return_value=conn):
                if fail:
                    with self.assertRaises(RuntimeError):
                        ExtremeValueStrategy().calculate_and_save(history([40,100,75]), {"code":"sz399006"})
                    conn.rollback.assert_called_once()
                    conn.commit.assert_not_called()
                else:
                    ExtremeValueStrategy().calculate_and_save(history([40,100,75]), {"code":"sz399006"})
                    conn.commit.assert_called_once()
                    sql, rows = cursor.executemany.call_args.args
                    self.assertNotIn("confirmed_date", sql)
                    self.assertNotIn("baseline_high", sql)
                    self.assertTrue(all(len(row) == 8 for row in rows))
            conn.close.assert_called_once()

    def test_latest_day_persistence_follows_thresholds(self):
        cases = (
            ("初始观察创新低", [40, 39], False),
            ("周期内创新高", [40, 100, 101], False),
            ("周期内小幅回撤", [40, 100, 99], False),
            ("首次开始周期", [40, 88], True),
            ("阶段高点确认", [40, 100, 75], True),
            ("阶段低点确认", [40, 100, 72, 90], True),
            ("警戒", [40, 100, 75, 65], True),
            ("再买入", [40, 100, 65, 68], True),
            ("再买入后卖出", [40, 100, 65, 68, 64], True),
            ("周期重置", [40, 100, 30], True),
        )
        strategy = ExtremeValueStrategy()
        basic = {"code": "sz399006"}
        for name, prices, triggered in cases:
            with self.subTest(name=name):
                conn = MagicMock()
                cursor = conn.cursor.return_value.__enter__.return_value
                cursor.fetchone.side_effect = [basic, {"latest_date": None}]
                cursor.fetchall.return_value = [
                    {"trade_date": str(day)[:10], "close": close}
                    for day, close in zip(history(prices)["trade_date"], prices)
                ]
                expected_prices = prices if triggered else prices[:-1]
                expected = strategy.analyze(history(expected_prices), basic)["records"]
                with patch("app.strategy.strategies.extreme_value.get_connection", return_value=conn):
                    strategy.calculate_and_save(history(prices), basic)
                saved = cursor.executemany.call_args.args[1]
                self.assertEqual(
                    [(row[1], row[2], row[3], row[5]) for row in saved],
                    [(row["trade_date"], row["record_type"], row["price"], row["reason"]) for row in expected],
                )

    def test_results_include_latest_close_without_a_saved_event(self):
        conn = MagicMock()
        cursor = conn.cursor.return_value.__enter__.return_value
        cursor.fetchall.side_effect = [
            [{"trade_date": "2020-01-01", "close": 40}, {"trade_date": "2020-01-02", "close": 39}],
            [],
            [],
        ]
        with patch("app.api.strategy.get_connection", return_value=conn):
            result = get_extreme_results("sz399006")
        self.assertEqual((result["last_date"], result["last_close"]), ("2020-01-02", 39.0))
        self.assertEqual(result["records"], [])
        conn.commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()

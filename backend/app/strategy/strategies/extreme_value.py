"""收盘价主要高点区间、多低点确认及独立交易提示。"""
from __future__ import annotations

import json
import re
from bisect import bisect_left, bisect_right
from decimal import Decimal
from math import isfinite
from pathlib import Path
from typing import Any

import pandas as pd

from app.db.connection import get_connection
from app.strategy.reminders import TRADE_TYPES, save_latest_reminder, trade_display_reason

TEMPLATE = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
DEFAULT_CONFIG = {key: param["default"] for key, param in TEMPLATE["params"].items()}


def _summarize_reason(kind: str, reason: str) -> str:
    if kind == "initial_low":
        return "开始纳入观察"
    if kind == "cycle_start":
        if "初始低点" in reason:
            return reason.split("；", 1)[-1].replace("初始低点", "初始点 ").replace("上涨达到", " 点上涨至 ")
        return "重置后起算"
    if kind == "cycle_reset":
        match = re.search(r"回撤[\d.]+%", reason)
        return f"跌幅{match[0].removeprefix('回撤')}，触发重置" if match else "跌幅触发重置"
    return reason


def summarize_records(records: list[dict[str, Any]], first_date: str | None,
                      last_date: str | None, closes: list[dict[str, Any]] | None = None,
                      display_closes: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    periods: dict[int, dict[str, Any]] = {}
    display_prices = {str(row["trade_date"]): float(row["close"]) for row in display_closes or []}
    records = [dict(event) for event in records]
    for event in records:
        number = event["cycle_no"]
        if number not in periods:
            periods[number] = {"number": number, "status": "initial" if number == 0 else "current",
                "start_date": first_date, "end_date": None, "high": None, "highs": [],
                "low": None, "lows": [],
                "warnings": [], "rebuys": [], "records": []}
        period = periods[number]
        kind = event["record_type"]
        if kind == "cycle_start":
            period["cycle_start"] = event
            period["start_date"] = event["trade_date"]
        elif kind == "cycle_reset":
            period["cycle_reset"] = event
            period["end_date"] = event["trade_date"]
            period["status"] = "completed"
        elif kind == "initial_low":
            period["low"] = event
        elif kind == "high":
            period["highs"].append(event)
        elif kind == "low":
            period["lows"].append(event)
        elif kind == "warning":
            period["warnings"].append(event)
        elif kind == "rebuy":
            period["rebuys"].append(event)
        period["records"].append(event)
    ordered = sorted(periods)
    if 0 in periods and 1 in periods:
        periods[0]["end_date"] = periods[1]["start_date"]
    for period in periods.values():
        highs = sorted(period["highs"], key=lambda e: e["trade_date"])
        lows = sorted(period["lows"], key=lambda e: e["trade_date"])
        period["highs"], period["lows"] = highs, lows
        if highs:
            period["high"] = min(highs, key=lambda e: (-e["price"], e["trade_date"]))
        if lows:
            period["low"] = min(lows, key=lambda e: (e["price"], e["trade_date"]))
        daily = sorted(
            (str(row["trade_date"]), float(row["close"])) for row in closes or []
            if str(row["trade_date"]) >= (period["start_date"] or "")
            and (not period["end_date"] or str(row["trade_date"]) < period["end_date"])
        )
        daily_indices = {day: i for i, (day, _) in enumerate(daily)}
        last_sell_date = last_rebuy_date = None
        for event in sorted(period["records"], key=lambda event: event["trade_date"]):
            kind, raw_reason = event["record_type"], event["reason"]
            event["reason"] = _summarize_reason(kind, raw_reason)
            event["drawdown_percent"] = None
            event["rebound_percent"] = None
            event["is_cycle_minimum"] = event is period["low"]
            event["is_cycle_maximum"] = event is period["high"]
            day = event["trade_date"]
            index = daily_indices.get(day)
            if kind == "warning":
                if raw_reason.startswith("再买入后"):
                    floor = re.search(r"最低收盘价 (\S+)$", raw_reason)
                    event["reason"] = "跌破前期低点"
                    if floor:
                        event["reason"] += f"（{float(floor[1]):.2f}）"
                    if last_sell_date and last_rebuy_date:
                        window = [(date, price) for date, price in daily if last_sell_date <= date <= last_rebuy_date]
                        if window:
                            floor_date, floor_price = min(window, key=lambda row: row[1])
                            if floor and floor[1] == f"{floor_price:g}":
                                event["reason"] = f"跌破前期低点（{floor_price:.2f}-{floor_date}）"
                else:
                    drop = re.search(r"警戒跌幅 (\S+)%[，,]", raw_reason)
                    event["reason"] = f"跌破{drop[1]}%警戒线" if drop else "跌破警戒线"
                last_sell_date, last_rebuy_date = day, None
            elif kind == "rebuy":
                if index is not None and index > 0:
                    previous_close = daily[index - 1][1]
                    gain = (event["price"] / previous_close - 1) * 100 if previous_close > 0 else None
                else:
                    saved_gain = re.search(r"涨幅 (\S+)%", raw_reason)
                    gain = float(saved_gain[1]) if saved_gain else None
                event["reason"] = f"当日涨幅 {gain:.2f}%" if gain is not None else "当日涨幅 —"
                last_rebuy_date = day
            if kind in TRADE_TYPES:
                event["display_reason"] = trade_display_reason(event["reason"], display_prices)

        high_dates = [high["trade_date"] for high in highs]
        low_dates = [low["trade_date"] for low in lows]
        first_low = 0
        for high in highs:
            day = high["trade_date"]
            end = bisect_left(low_dates, day)
            baseline = min(lows[first_low:end], key=lambda low: low["price"], default=None)
            high["reason"] = "—"
            if baseline and baseline["price"] > 0:
                gain = (high["price"] / baseline["price"] - 1) * 100
                high["reason"] = f"涨幅 {gain:.2f}%（{baseline['price']:.2f}-{baseline['trade_date']}）"
            first_low = bisect_right(low_dates, day, lo=end)

        for index_in_lows, low in enumerate(lows):
            preceding = bisect_right(high_dates, low["trade_date"])
            baseline = highs[preceding - 1] if preceding else period.get("cycle_start")
            low["reason"] = "—"
            if baseline and baseline["price"] > 0:
                drawdown = (1 - low["price"] / baseline["price"]) * 100
                low["drawdown_percent"] = drawdown
                low["reason"] = f"跌幅 {drawdown:.2f}%（{baseline['price']:.2f}-{baseline['trade_date']}）"
            index = daily_indices.get(low["trade_date"])
            if index is None:
                continue
            end = low_dates[index_in_lows + 1] if index_in_lows + 1 < len(lows) else last_date
            subsequent = [(day, price) for day, price in daily[index:] if day <= (end or low["trade_date"])]
            if subsequent and low["price"] > 0:
                _, rebound_price = max(subsequent, key=lambda row: row[1])
                low["rebound_percent"] = (rebound_price / low["price"] - 1) * 100
    return {"first_date": first_date, "last_date": last_date,
            "completed_count": sum(p["status"] == "completed" for p in periods.values()),
            "periods": [periods[n] for n in reversed(ordered)], "records": records}


def build_display_periods(summary: dict[str, Any], closes: list[dict[str, Any]],
                          config: dict[str, Any]) -> list[dict[str, Any]]:
    """在已保存的周期内重算前复权展示极值，保留策略信号日期。"""
    params = parse_config(config)
    prices = {str(row["trade_date"]): float(row["close"]) for row in closes}
    display_records = []
    next_id = -1
    for period in summary["periods"]:
        saved = [event for event in period["records"] if event["record_type"] not in {"high", "low"}]
        if any(event["trade_date"] not in prices for event in saved):
            return []
        for event in saved:
            price = prices[event["trade_date"]]
            display_records.append({**event, "price": price, "close_price": price})
        if period["status"] == "initial":
            continue
        region = [{"trade_date": day, "close": price} for day, price in prices.items()
                  if period["start_date"] <= day and (not period["end_date"] or day < period["end_date"])]
        extremes = ExtremeValueStrategy()._analyze_region(pd.DataFrame(region), {}, params, display_only=True)
        for event in extremes["records"]:
            if event["record_type"] in {"high", "low"}:
                display_records.append({**event, "id": next_id, "cycle_no": period["number"]})
                next_id -= 1

    display = summarize_records(display_records, summary["first_date"], summary["last_date"], closes, closes)
    initial = next((event for event in display["records"] if event["record_type"] == "initial_low"), None)
    original = {event["id"]: event for event in summary["records"]}
    for period in display["periods"]:
        for event in period["records"]:
            kind, day = event["record_type"], event["trade_date"]
            price = event["price"]
            if kind == "cycle_start" and period["number"] == 1 and initial:
                source = original[event["id"]]["reason"]
                multiple = re.search(r"上涨至 ([\d.]+)倍", source)
                if multiple and initial["price"] > 0:
                    factor = float(multiple[1])
                    event["display_reason"] = (
                        f"初始点 {initial['price']:.2f} × {factor:g} = {initial['price'] * factor:.2f}"
                    )
                else:
                    event["display_reason"] = "初始上涨倍数参考价 —"
            elif kind == "warning":
                source = original[event["id"]]["reason"]
                if source.startswith("跌破前期低点"):
                    event["display_reason"] = trade_display_reason(source, prices)
                else:
                    drop = re.search(r"跌破([\d.]+)%警戒线", source)
                    if drop:
                        high = max((close for date, close in prices.items()
                                    if period["start_date"] <= date <= day), default=0)
                        if high > 0:
                            event["display_reason"] = f"{drop[1]}% 警戒参考价 {high * (1 - float(drop[1]) / 100):.2f}"
            elif kind == "cycle_reset" and period["high"] and period["high"]["price"] > 0:
                high = period["high"]["price"]
                event["display_reason"] = f"前复权回撤 {(1 - price / high) * 100:.2f}%，周期重置"
    return display["periods"]


def parse_config(config: dict[str, Any]) -> dict[str, float]:
    unknown = config.keys() - DEFAULT_CONFIG.keys()
    if unknown:
        raise ValueError(f"未知参数: {', '.join(sorted(unknown))}")
    result = DEFAULT_CONFIG | config
    for key, value in result.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
            raise ValueError(f"{key} 必须是有限数值")
        bounds = TEMPLATE["params"][key]
        if value <= bounds["min"] or (bounds["max"] is not None and value >= bounds["max"]):
            raise ValueError(f"{key} 超出允许范围，请参考参数说明")
    return result


class ExtremeValueStrategy:
    name = "extreme_value"

    def analyze(self, kline: pd.DataFrame, basic: dict[str, Any],
                config: dict[str, Any] | None = None, *, for_storage: bool = False) -> dict[str, Any]:
        params = parse_config(config or {})
        code = str(basic.get("code", ""))
        result: dict[str, Any] = {"code": code, "records": []}
        if kline.empty:
            return result
        if not {"trade_date", "close"}.issubset(kline.columns):
            raise ValueError("日线缺少trade_date或close")
        data = kline.copy()
        data["trade_date"] = pd.to_datetime(data["trade_date"], errors="coerce").dt.normalize()
        data["close"] = pd.to_numeric(data["close"], errors="coerce")
        data = data[data["close"].map(lambda p: pd.notna(p) and isfinite(p) and p > 0)]
        data = data.dropna(subset=["trade_date"]).sort_values("trade_date", kind="stable").drop_duplicates("trade_date").reset_index(drop=True)
        if data.empty:
            return result
        prices = data["close"].tolist()
        dates = data["trade_date"].dt.strftime("%Y-%m-%d").tolist()
        records = result["records"]

        def marker(kind: str, index: int, number: int, reason: str) -> None:
            records.append({"code": code, "trade_date": dates[index], "record_type": kind,
                "price": float(prices[index]), "close_price": float(prices[index]),
                "cycle_no": number, "is_latest_extreme": int(kind == "initial_low"), "reason": reason})

        lowest, start = 0, None
        for i in range(1, len(prices)):
            if prices[i] < prices[lowest]:
                lowest = i
            if prices[i] >= prices[lowest] * params["initial_high_multiple"]:
                start = i
                break
        marker("initial_low", lowest, 0, f"初始最低收盘价 {prices[lowest]:g}，首次上涨{params['initial_high_multiple']:g}倍的起算点")
        if start is None:
            if for_storage and lowest == len(prices) - 1:
                return self.analyze(data.iloc[:-1], basic, params)
            return result
        starts = [start]
        highest = prices[start]
        for i in range(start + 1, len(prices)):
            if prices[i] <= highest * (1 - params["cycle_reset_drop_percent"] / 100):
                starts.append(i)
                highest = prices[i]
            else:
                highest = max(highest, prices[i])
        latest_triggered = starts[-1] == len(prices) - 1
        for outer, begin in enumerate(starts):
            stop = starts[outer + 1] if outer + 1 < len(starts) else len(prices)
            region_result = self._analyze_region(data.iloc[begin:stop], basic, params)
            region = region_result["records"]
            if stop == len(prices):
                latest_triggered |= region_result["last_day_triggered"]
            for event in region:
                event["cycle_no"] = outer + 1
            first_number = outer + 1
            marker("cycle_start", begin, first_number,
                f"外层周期{outer + 1}开始；" + (f"初始低点{prices[lowest]:g}上涨达到{params['initial_high_multiple']:g}倍" if outer == 0 else "70%等配置回撤触发后重新起算"))
            records.extend(region)
            if stop < len(prices):
                baseline = max(prices[begin:stop])
                marker("cycle_reset", stop, outer + 1,
                    f"周期最高收盘价{baseline:g}，当日收盘{prices[stop]:g}，回撤{(1-prices[stop]/baseline)*100:g}%，达到{params['cycle_reset_drop_percent']:g}%重置")
        if for_storage and not latest_triggered:
            return self.analyze(data.iloc[:-1], basic, params)
        records.sort(key=lambda e: (e["trade_date"], e["cycle_no"]))
        return result

    def _analyze_region(self, kline: pd.DataFrame, basic: dict[str, Any],
                config: dict[str, Any] | None = None, *, display_only: bool = False) -> dict[str, Any]:
        params = parse_config(config or {})
        code = str(basic.get("code", ""))
        records: list[dict[str, Any]] = []
        result = {"code": code, "records": records, "last_day_triggered": False}
        if kline.empty:
            return result
        missing = {"trade_date", "close"} - set(kline.columns)
        if missing:
            raise ValueError(f"日线缺少字段: {', '.join(sorted(missing))}")
        data = kline.copy()
        data["trade_date"] = pd.to_datetime(data["trade_date"], errors="coerce").dt.normalize()
        data["close"] = pd.to_numeric(data["close"], errors="coerce")
        data = data[data["close"].map(lambda p: pd.notna(p) and isfinite(p) and (display_only or p > 0))]
        data = data.dropna(subset=["trade_date"]).sort_values("trade_date", kind="stable").drop_duplicates("trade_date")
        if data.empty:
            return result
        prices = [float(p) for p in data["close"]]
        dates = data["trade_date"].dt.strftime("%Y-%m-%d").tolist()
        ratio = params["interval_percent"] / 100
        trigger_days: set[int] = set()
        peaks: list[tuple[int, str | None]] = []
        peak = 0
        for i in range(1, len(prices)):
            if prices[i] > prices[peak]:
                peak = i
            if prices[peak] > 0 and prices[i] <= prices[peak] * (1 - ratio) and (not peaks or peak != peaks[-1][0]):
                peaks.append((peak, dates[i]))
                trigger_days.add(i)
        if not peaks or prices[peak] > prices[peaks[-1][0]]:
            peaks.append((peak, None))

        def add(kind: str, index: int, number: int, reason: str,
                confirmed: str | None = None, baseline: float | None = None) -> None:
            records.append({"code": code, "trade_date": dates[index], "record_type": kind,
                "price": prices[index], "close_price": prices[index], "cycle_no": number,
                "is_latest_extreme": int(kind == "high"),
                "reason": reason})

        for number, (start, confirmed) in enumerate(peaks, 1):
            end = peaks[number][0] if number < len(peaks) else len(prices) - 1
            add("high", start, number,
                f"主要最高收盘价 {prices[start]:g}；" + (f"后续收盘回撤达到{params['interval_percent']:g}%确认" if confirmed else "本区域最高收盘价；突破前高后保留最终最高值"), confirmed)
            minimum = min(range(start, end + 1), key=prices.__getitem__)
            falling, trough, rebound_high = False, start, start
            for i in range(start + 1, end + 1):
                if falling:
                    if prices[i] < prices[trough]:
                        trough = i
                    if prices[trough] > 0 and prices[i] >= prices[trough] * (1 + ratio):
                        trigger_days.add(i)
                        add("low", trough, number,
                            f"最低收盘价 {prices[trough]:g}；后续收盘反弹达到{params['interval_percent']:g}%确认；区间基准 {prices[start]:g}",
                            dates[i], prices[start])
                        falling, rebound_high = False, i
                else:
                    if prices[i] > prices[rebound_high]:
                        rebound_high = i
                    if prices[i] <= prices[rebound_high] * (1 - ratio):
                        trigger_days.add(i)
                        falling, trough = True, i

            if minimum == start or prices[minimum] > prices[start] * (1 - ratio):
                continue
            minimum_event = next((event for event in records
                                  if event["cycle_no"] == number and event["record_type"] == "low"
                                  and event["trade_date"] == dates[minimum]), None)
            if minimum_event is None:
                add("low", minimum, number,
                    f"相对阶段高点回撤达到{params['interval_percent']:g}%；区间最低收盘价，不要求反弹确认")
                minimum_event = records[-1]
            else:
                minimum_event["reason"] += "；同时为区间最低收盘价"
            minimum_event["is_latest_extreme"] = 1

        # 提示只依赖当日已知价格；事后区间归属不反向改变信号。
        highest = prices[0]
        warning_multiplier = 1 - params["warning_drop_percent"] / 100
        rebuy_key = "rebuy_rise_percent_growth" if code.startswith(("sz300", "sz301", "sh688", "sh689")) else "rebuy_rise_percent"
        rebuy_multiplier = 1 + Decimal(str(params[rebuy_key])) / 100
        lowest_since_sell: float | None = None
        rebuy_sell_floor: float | None = None
        high_at_rebuy = 0.0
        for i in (() if display_only else range(1, len(prices))):
            close, previous_close = prices[i], prices[i - 1]
            if lowest_since_sell is not None:
                lowest_since_sell = min(lowest_since_sell, close)
                if Decimal(str(close)) > Decimal(str(previous_close)) * rebuy_multiplier:
                    trigger_days.add(i)
                    add("rebuy", i, 1, f"单日收盘涨幅 {(close / previous_close - 1) * 100:g}%，达到再买入条件")
                    rebuy_sell_floor, lowest_since_sell = lowest_since_sell, None
                    high_at_rebuy = max(highest, close)
            else:
                line = highest * warning_multiplier
                below_floor = rebuy_sell_floor is not None and close < rebuy_sell_floor
                line_crossed = highest > high_at_rebuy and previous_close > line >= close
                if below_floor or line_crossed:
                    trigger_days.add(i)
                    if below_floor:
                        add("warning", i, 1, f"再买入后收盘跌破上次卖出后的最低收盘价 {rebuy_sell_floor:g}")
                    else:
                        add("warning", i, 1,
                            f"基准最高收盘价 {highest:g}，警戒跌幅 {params['warning_drop_percent']:g}%，警戒线 {line:g}，前收盘 {previous_close:g}，当日收盘 {close:g}，收盘下穿")
                    lowest_since_sell, rebuy_sell_floor = close, None
            highest = max(highest, close)
        # 阶段划分仅用于识别极值；全部记录归属同一个周期。
        unique: dict[tuple[str, str, float], dict[str, Any]] = {}
        for event in records:
            event["cycle_no"] = 1
            event["is_latest_extreme"] = 0
            key = (event["record_type"], event["trade_date"], event["price"])
            if key not in unique:
                unique[key] = event
        records[:] = unique.values()
        for kind in ("high", "low"):
            extremes = [e for e in records if e["record_type"] == kind]
            if extremes:
                chosen = min(extremes, key=lambda e: (-e["price"] if kind == "high" else e["price"], e["trade_date"]))
                chosen["is_latest_extreme"] = 1
        records.sort(key=lambda event: (event["trade_date"], event["cycle_no"]))
        result["last_day_triggered"] = len(prices) - 1 in trigger_days
        return result

    def calculate_and_save(
        self, kline: pd.DataFrame, basic: dict[str, Any], config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        result = self.analyze(kline, basic, config, for_storage=True)
        code = result["code"]
        if not code:
            raise ValueError("保存策略结果必须提供股票代码")
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT code FROM stock_info WHERE code = %s FOR UPDATE", (code,))
                if cursor.fetchone() is None:
                    raise ValueError(f"股票不存在: {code}")
                cursor.execute("DELETE FROM strategy_extreme_record WHERE code = %s", (code,))
                if result["records"]:
                    cursor.executemany(
                        """INSERT INTO strategy_extreme_record
                           (code, trade_date, record_type, price, close_price, reason, cycle_no, is_latest_extreme)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                        [(row["code"], row["trade_date"], row["record_type"], row["price"],
                          row["close_price"], row["reason"], row["cycle_no"], row["is_latest_extreme"])
                         for row in result["records"]],
                    )
                if any(row["record_type"] in TRADE_TYPES for row in result["records"]):
                    valid_closes: dict[str, float] = {}
                    for day, close in zip(pd.to_datetime(kline["trade_date"], errors="coerce"),
                                          pd.to_numeric(kline["close"], errors="coerce")):
                        if pd.notna(day) and pd.notna(close) and isfinite(close) and close > 0:
                            valid_closes.setdefault(day.strftime("%Y-%m-%d"), float(close))
                    dates = sorted(valid_closes)
                    closes = [{"trade_date": day, "close": valid_closes[day]} for day in dates]
                    summary = summarize_records(result["records"], dates[0] if dates else None,
                                                dates[-1] if dates else None, closes)
                    save_latest_reminder(cursor, code, summary["records"])
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return result

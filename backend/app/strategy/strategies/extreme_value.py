"""历史前复权日线区间回撤、周期重置、阶段极值及回测买卖点。"""
from __future__ import annotations

import json
import re
from bisect import bisect_left, bisect_right
from decimal import Decimal, ROUND_HALF_UP, localcontext
from math import isfinite
from pathlib import Path
from typing import Any

import pandas as pd

from app.db.connection import get_connection
from app.strategy.reminders import TRADE_TYPES, trade_display_reason

TEMPLATE = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
DEFAULT_CONFIG = {key: param["default"] for key, param in TEMPLATE["params"].items()}
BACKTEST_START = "2009-01-01"


def progressive_round(value: Decimal | float | str, places: int = 0) -> Decimal:
    number = Decimal(str(value))
    exponent = number.as_tuple().exponent
    with localcontext() as context:
        context.prec = max(40, len(number.as_tuple().digits) + places + 2)
        while exponent < -places:
            exponent += 1
            number = number.quantize(Decimal(1).scaleb(exponent), rounding=ROUND_HALF_UP)
    return number


def range_drawdown(high: Any, price: Any, origin: Any) -> Decimal | None:
    high, price, origin = (Decimal(str(value)) for value in (high, price, origin))
    if high <= origin:
        return None
    with localcontext() as context:
        context.prec = 28
        return (high - price) / (high - origin) * 100


def _summarize_reason(kind: str, reason: str) -> str:
    if kind == "cycle_start":
        return reason
    if kind == "cycle_reset":
        return reason
    return reason


def summarize_records(records: list[dict[str, Any]], first_date: str | None,
                      last_date: str | None, closes: list[dict[str, Any]] | None = None,
                      display_closes: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    periods: dict[int, dict[str, Any]] = {}
    display_prices = {str(row["trade_date"]): float(row["close"]) for row in display_closes or []}
    display_lows = {str(row["trade_date"]): float(row.get("low", row["close"])) for row in display_closes or []}
    records = [dict(event) for event in records]
    for event in records:
        number = event["cycle_no"]
        if number not in periods:
            periods[number] = {"number": number, "status": "current",
                "start_date": first_date, "end_date": None, "high": None, "highs": [],
                "low": None, "lows": [],
                "warnings": [], "rebuys": [], "records": []}
        period = periods[number]
        kind = event["record_type"]
        if kind == "cycle_start":
            period["cycle_start"] = event
            period["start_date"] = event["trade_date"]
        elif kind == "high_start":
            period["high_start"] = event
        elif kind == "cycle_high":
            period["cycle_high"] = event
        elif kind == "cycle_reset":
            period["cycle_reset"] = event
            period["end_date"] = event["trade_date"]
            period["status"] = "completed"
        elif kind == "high":
            period["highs"].append(event)
        elif kind == "low":
            period["lows"].append(event)
        elif kind == "warning":
            period["warnings"].append(event)
        elif kind == "rebuy":
            period["rebuys"].append(event)
        period["records"].append(event)
    ordered = sorted(n for n, period in periods.items()
                     if "cycle_start" in period and "high_start" in period)
    for period in periods.values():
        origins = sorted((event for event in period["records"]
                          if event["record_type"] in {"cycle_start"}),
                         key=lambda event: event["trade_date"])
        period["origin"] = origins[-1] if origins else None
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
        for event in sorted(period["records"], key=lambda event: event["trade_date"]):
            kind, raw_reason = event["record_type"], event["reason"]
            event["reason"] = _summarize_reason(kind, raw_reason)
            event["drawdown_percent"] = None
            event["rebound_percent"] = None
            event["is_cycle_minimum"] = event is period["low"]
            event["is_cycle_maximum"] = event is period["high"]
            day = event["trade_date"]
            index = daily_indices.get(day)
            if kind in TRADE_TYPES:
                event["display_reason"] = trade_display_reason(event["reason"], display_lows if kind == "warning" else display_prices)

        high_dates = [high["trade_date"] for high in highs]
        low_dates = [low["trade_date"] for low in lows]
        first_low = 0
        for high in highs:
            day = high["trade_date"]
            end = bisect_left(low_dates, day)
            origin = next((event for event in reversed(origins) if event["trade_date"] <= day), None)
            baseline = min((low for low in lows[first_low:end]
                            if not origin or low["trade_date"] >= origin["trade_date"]),
                           key=lambda low: low["price"], default=origin)
            high["reason"] = "—"
            if baseline and baseline["price"] > 0:
                gain = (high["price"] / baseline["price"] - 1) * 100
                high["reason"] = f"涨幅 {gain:.2f}%（{baseline['price']:.2f}-{baseline['trade_date']}）"
            first_low = bisect_right(low_dates, day, lo=end)

        for index_in_lows, low in enumerate(lows):
            preceding = bisect_right(high_dates, low["trade_date"])
            baseline = highs[preceding - 1] if preceding else None
            low["reason"] = "—"
            origin = next((event for event in reversed(origins) if event["trade_date"] <= low["trade_date"]), None)
            if baseline and origin and baseline["trade_date"] < origin["trade_date"]:
                baseline = None
            drawdown = range_drawdown(baseline["price"], low["price"], origin["price"]) if baseline and origin else None
            if baseline and baseline["price"] > 0:
                decline = (baseline["price"] - low["price"]) / baseline["price"] * 100
                low["reason"] = f"跌幅 {decline:.2f}%（{baseline['price']:.2f}-{baseline['trade_date']}）"
            if drawdown is not None:
                low["drawdown_percent"] = float(drawdown)
            index = daily_indices.get(low["trade_date"])
            if index is None:
                continue
            end = low_dates[index_in_lows + 1] if index_in_lows + 1 < len(lows) else last_date
            subsequent = [(day, price) for day, price in daily[index:] if day <= (end or low["trade_date"])]
            if subsequent and low["price"] > 0:
                _, rebound_price = max(subsequent, key=lambda row: row[1])
                low["rebound_percent"] = (rebound_price / low["price"] - 1) * 100
        origin = period["origin"]
        rows = [row for row in closes or [] if origin and str(row["trade_date"]) >= origin["trade_date"]
                and (not period["end_date"] or str(row["trade_date"]) < period["end_date"])]
        period["current_drawdown_percent"] = None
        active = period["status"] == "current" and any(event["record_type"] == "high_start" and origin and event["trade_date"] >= origin["trade_date"]
                     for event in period["records"])
        period["high_active"] = active
        if rows and origin and active:
            highest = max(float(row.get("high", row["close"])) for row in rows)
            latest = max(rows, key=lambda row: str(row["trade_date"]))
            drawdown = range_drawdown(highest, latest["close"], origin["price"])
            period["current_drawdown_percent"] = float(drawdown) if drawdown is not None else None
    return {"first_date": first_date, "last_date": last_date,
            "completed_count": sum(periods[n]["status"] == "completed" for n in ordered),
            "periods": [periods[n] for n in reversed(ordered)], "records": records}


def build_display_periods(summary: dict[str, Any], closes: list[dict[str, Any]],
                          config: dict[str, Any]) -> list[dict[str, Any]]:
    """在已保存的周期内重算前复权展示极值，保留策略信号日期。"""
    params = parse_config(config)
    prices = {str(row["trade_date"]): float(row["close"]) for row in closes}
    low_prices = {str(row["trade_date"]): float(row.get("low", row["close"])) for row in closes}
    high_prices = {str(row["trade_date"]): float(row.get("high", row["close"])) for row in closes}
    display_records = []
    next_id = -1
    for period in summary["periods"]:
        saved = [event for event in period["records"] if event["record_type"] not in {"high", "low", "origin_low", "peak_update"}]
        if any(event["trade_date"] not in prices for event in saved):
            return []
        for event in saved:
            day = event["trade_date"]
            price = low_prices[day] if event["record_type"] in {"origin_low", "cycle_start", "cycle_reset"} else prices[day]
            if event["record_type"] == "cycle_high":
                price = high_prices[day]
            if event["record_type"] == "high_start":
                origin = max((record for record in saved if record["record_type"] in {"cycle_start"}
                              and record["trade_date"] <= day), key=lambda record: record["trade_date"])
                price = max(float(row.get("high", row["close"])) for row in closes
                            if origin["trade_date"] <= str(row["trade_date"]) <= day)
            display_records.append({**event, "price": price, "close_price": prices[day]})
        activations = [event for event in saved if event["record_type"] == "high_start"]
        for activation in activations:
            stop = min((event["trade_date"] for event in saved
                        if event["record_type"] in {"cycle_reset"}
                        and event["trade_date"] >= activation["trade_date"]), default=period["end_date"])
            region = [{"trade_date": day, "close": price} for day, price in prices.items()
                      if activation["trade_date"] <= day and (not stop or day < stop)]
            extremes = ExtremeValueStrategy()._analyze_region(pd.DataFrame(region), {}, params, display_only=True)
            for event in extremes["records"]:
                if event["record_type"] in {"high", "low"}:
                    display_records.append({**event, "id": next_id, "cycle_no": period["number"]})
                    next_id -= 1

    display = summarize_records(display_records, summary["first_date"], summary["last_date"], closes, closes)
    for period in display["periods"]:
        for event in period["warnings"]:
            source = event["reason"].split("\n", 1)[0]
            if "止损阈值" not in source:
                continue
            day = event["trade_date"]
            origin = period["origin"]
            if origin is None or day < origin["trade_date"]:
                continue
            high = max(float(row.get("high", row["close"])) for row in closes
                       if origin["trade_date"] <= str(row["trade_date"]) <= day)
            line = high - (high - origin["price"]) * params["warning_drop_percent"] / 100
            event["display_reason"] = f"{source}\n前复权止损参考价 {line:.2f}（逐位取整后严格比较）"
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


def _add_executions(records: list[dict[str, Any]], dates: list[str], opens: list[Decimal]) -> None:
    """在下一有效交易日开盘成交，事件日期仍为收盘确认信号的日期。"""
    next_open = dict(zip(dates[:-1], zip(dates[1:], opens[1:])))
    cash = cost = Decimal(0)
    position = trade_no = 0
    last_execution_date = None
    for event in records:
        kind = event["record_type"]
        execution = next_open.get(event["trade_date"])
        if kind not in {"rebuy", "warning"} or execution is None:
            continue
        day, price = execution
        if day == last_execution_date:
            continue
        realized = None
        if kind == "rebuy" and not position:
            quantity = 1000 if trade_no == 0 else int(cash // (price * 100)) * 100
            if quantity == 0:
                continue
            amount = price * quantity
            if trade_no:
                cash -= amount
            position, cost = quantity, amount
        elif kind == "warning" and position:
            quantity = position
            amount = price * quantity
            cash += amount
            realized = amount - cost
            position, cost = 0, Decimal(0)
        else:
            continue
        trade_no += 1
        last_execution_date = day
        event.update(execution_date=day, execution_price=price, trade_no=trade_no,
                     trade_qty=quantity, trade_amount=amount, position_qty_after=position,
                     cash_after=cash, realized_pnl=realized)


class ExtremeValueStrategy:
    name = "extreme_value"

    def analyze(self, kline: pd.DataFrame, basic: dict[str, Any],
                config: dict[str, Any] | None = None) -> dict[str, Any]:
        params = parse_config(config or {})
        code = str(basic.get("code", ""))
        result: dict[str, Any] = {"code": code, "records": []}
        if kline.empty:
            return result
        if not {"trade_date", "high", "low", "close"}.issubset(kline.columns):
            raise ValueError("日线缺少trade_date、high、low或close")
        data = kline.copy()
        data["trade_date"] = pd.to_datetime(data["trade_date"], errors="coerce").dt.normalize()
        for column in ("high", "low", "close"):
            data[column] = pd.to_numeric(data[column], errors="coerce")
            data = data[data[column].map(lambda price: pd.notna(price) and isfinite(price) and price > 0)]
        data = data[(data["low"] <= data["close"]) & (data["close"] <= data["high"])]
        data = data[data["trade_date"] >= BACKTEST_START]
        data = data.dropna(subset=["trade_date"]).sort_values("trade_date", kind="stable").drop_duplicates("trade_date").reset_index(drop=True)
        if data.empty:
            return result
        prices = data["close"].tolist()
        dates = data["trade_date"].dt.strftime("%Y-%m-%d").tolist()
        records = result["records"]

        highs = [Decimal(str(value)) for value in data["high"]]
        lows = [Decimal(str(value)) for value in data["low"]]
        closes = [Decimal(str(value)) for value in prices]

        def marker(kind: str, index: int, number: int, reason: str, price: Decimal | None = None) -> None:
            records.append({"code": code, "trade_date": dates[index], "record_type": kind,
                "price": float(closes[index] if price is None else price), "close_price": float(closes[index]),
                "cycle_no": number, "is_latest_extreme": 0, "reason": reason})

        growth = code.startswith(("sz300", "sz301", "sh688", "sh689"))
        rebuy_key = "rebuy_rise_percent_growth" if growth else "rebuy_rise_percent"
        rebuy_threshold = Decimal(str(params[rebuy_key]))
        mild_threshold = Decimal("7" if growth else "3.5")
        warning_threshold = Decimal(str(params["warning_drop_percent"]))
        reset_threshold = Decimal(str(params["cycle_reset_drop_percent"]))
        multiple_threshold = Decimal(str(params["initial_high_multiple"]))
        # 周期按原规则独立划分，买入、卖出或候选期创新低都不会创建周期。
        origin = peak = 0
        number = 1
        active_begin: int | None = None
        active_regions: list[tuple[int, int, int]] = []
        cycle_numbers = [number] * len(prices)
        for index in range(len(prices)):
            cycle_numbers[index] = number
            new_high = highs[index] > highs[peak]
            if new_high:
                peak = index
            if active_begin is None:
                if lows[index] < lows[origin]:
                    origin = peak = index
                    continue
                multiple = progressive_round(highs[peak] / lows[origin], 2)
                if multiple <= multiple_threshold:
                    continue
                active_begin = index
                marker("cycle_start", origin, number, "以候选低点作为周期起点", lows[origin])
                marker("high_start", index, number, f"累计最高价达到起点低价的 {multiple:.2f} 倍，启用高点", highs[peak])
            drop_low = range_drawdown(highs[peak], lows[index], lows[origin])
            if drop_low is not None and progressive_round(drop_low) > reset_threshold:
                reason = f"区间回撤{drop_low:.6f}%，逐位取整{progressive_round(drop_low)}% > {reset_threshold:g}%，周期结束"
                marker("cycle_high", peak, number, "周期结束前的最终累计最高价", highs[peak])
                marker("cycle_reset", index, number, reason, lows[index])
                active_regions.append((active_begin, index, number))
                active_begin = None
                origin = peak = index
                number += 1
        if active_begin is not None:
            marker("cycle_high", peak, number, "截至最新行情的累计最高价", highs[peak])
            active_regions.append((active_begin, len(prices), number))

        origin = peak = 0
        sold_on: int | None = None
        rebuy_high: Decimal | None = None
        rebuy_floor: int | None = None
        mild_days: list[int] = []
        marker("rebuy", 0, cycle_numbers[0], "初始时间点买入")
        for index in range(1, len(prices)):
            number = cycle_numbers[index]
            if highs[index] > highs[peak]:
                peak = index
            new_low = lows[index] < lows[origin]
            high_confirmed = progressive_round(highs[peak] / lows[origin], 2) > multiple_threshold
            drop_low = range_drawdown(highs[peak], lows[index], lows[origin]) if high_confirmed else None
            deep_reset = drop_low is not None and progressive_round(drop_low) > reset_threshold
            if new_low or deep_reset:
                reason = (f"跌破起点低点（{lows[origin]:.2f}-{dates[origin]}），调整为新起点" if new_low else
                          f"区间回撤{drop_low:.6f}%，逐位取整{progressive_round(drop_low)}% > {reset_threshold:g}%，交易起点重置")
                if sold_on is None:
                    marker("warning", index, number, reason + "，持仓清仓")
                    sold_on = index
                    mild_days = []
                origin = peak = index
                rebuy_high = rebuy_floor = None
                if sold_on == index:
                    continue
            if sold_on is not None:
                gain = ((closes[index] / closes[index - 1] - 1) * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
                mild_days = [day for day in mild_days if day >= index - 9]
                if mild_threshold <= gain < rebuy_threshold:
                    mild_days.append(index)
                if not code.startswith("bj") and (gain >= rebuy_threshold or len(mild_days) >= 2):
                    reason = (f"单日收盘涨幅 {gain:g}%，达到再买入条件" if gain >= rebuy_threshold else
                              f"卖出后最近10个交易日内{len(mild_days)}次收盘涨幅达到{mild_threshold:g}%且低于{rebuy_threshold:g}%，再买入")
                    marker("rebuy", index, number, reason)
                    rebuy_high = highs[peak]
                    rebuy_floor = min(range(peak, index + 1), key=lows.__getitem__)
                    sold_on = None
                    mild_days = []
                continue
            if rebuy_high is not None and highs[peak] > rebuy_high:
                rebuy_high = rebuy_floor = None
            below_floor = rebuy_floor is not None and lows[index] < lows[rebuy_floor]
            drop_close = (range_drawdown(highs[peak], closes[index], lows[origin])
                          if high_confirmed and rebuy_high is None else None)
            below_line = drop_close is not None and progressive_round(drop_close) > warning_threshold
            if below_floor or below_line:
                if below_floor:
                    reason = f"跌破前期低点（{lows[rebuy_floor]:.2f}-{dates[rebuy_floor]}），再买入后未突破前高"
                else:
                    reason = f"区间回撤{drop_close:.6f}%，逐位取整{progressive_round(drop_close)}% > {warning_threshold:g}%止损阈值"
                    line = highs[peak] - (highs[peak] - lows[origin]) * warning_threshold / 100
                    reason += f"\n前复权止损参考价 {line:.2f}（逐位取整后严格比较）"
                marker("warning", index, number, reason)
                sold_on = index
                rebuy_high = rebuy_floor = None
                mild_days = []
        for begin, stop, outer in active_regions:
            region = self._analyze_region(data.iloc[begin:stop], basic, params, display_only=True)["records"]
            for event in region:
                event["cycle_no"] = outer
            records.extend(region)
        records.sort(key=lambda e: (e["trade_date"], e["cycle_no"]))
        if "open" in data:
            opens = [Decimal(str(value)) for value in pd.to_numeric(data["open"], errors="coerce")]
            if any(not price.is_finite() or price <= 0 for price in opens):
                raise ValueError("前复权开盘价无效，请先更新数据后重新计算")
            _add_executions(records, dates, opens)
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
        if "open" not in kline:
            raise ValueError("日线缺少真实前复权开盘价")
        result = self.analyze(kline, basic, config)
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
                           (code, trade_date, record_type, price, close_price, reason, cycle_no, is_latest_extreme,
                            execution_date, execution_price, trade_no, trade_qty, trade_amount,
                            position_qty_after, cash_after, realized_pnl)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                        [(row["code"], row["trade_date"], row["record_type"], row["price"],
                          row["close_price"], row["reason"], row["cycle_no"], row["is_latest_extreme"],
                          row.get("execution_date"), row.get("execution_price"), row.get("trade_no"),
                          row.get("trade_qty"), row.get("trade_amount"), row.get("position_qty_after"),
                          row.get("cash_after"), row.get("realized_pnl"))
                         for row in result["records"] if row["record_type"] not in {"high", "low"}],
                    )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return result

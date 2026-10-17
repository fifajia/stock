"""极值策略参数与独立触发记录计算。"""
from __future__ import annotations

import json
from math import isfinite
from pathlib import Path
from typing import Any

import pandas as pd

from app.db.connection import get_connection


TEMPLATE = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
DEFAULT_CONFIG = {key: param["default"] for key, param in TEMPLATE["params"].items()}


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

    def analyze(
        self,
        kline: pd.DataFrame,
        basic: dict[str, Any],
        config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        params = parse_config(config or {})
        code = str(basic.get("code", ""))
        records: list[dict[str, Any]] = []
        result = {"code": code, "records": records}
        if kline.empty:
            return result
        required = {"trade_date", "open", "high", "low", "close"}
        missing = required - set(kline.columns)
        if missing:
            raise ValueError(f"日线缺少字段: {', '.join(sorted(missing))}")
        data = kline.copy()
        data["trade_date"] = pd.to_datetime(data["trade_date"], errors="coerce").dt.normalize()
        for column in ("open", "high", "low", "close"):
            data[column] = pd.to_numeric(data[column], errors="coerce")
            data = data[data[column].map(lambda value: pd.notna(value) and isfinite(value) and value > 0)]
        data = data.dropna(subset=["trade_date"]).sort_values("trade_date", kind="stable").drop_duplicates("trade_date")
        if data.empty:
            return result

        def record(kind: str, day: str, price: float, close: float, reason: str) -> None:
            records.append({"code": code, "trade_date": day, "record_type": kind,
                            "price": price, "close_price": close, "reason": reason})

        first = data.iloc[0]
        lowest = float(first["open"])
        low_day = first["trade_date"].strftime("%Y-%m-%d")
        low_close = float(first["close"])
        highest: float | None = None
        warned = False
        record("initial_low", low_day, lowest, low_close, f"首条有效日线开盘价 {lowest:g}，建立初始最低值")
        for row in data.iloc[1:].itertuples(index=False):
            day = row.trade_date.strftime("%Y-%m-%d")
            close = float(row.close)
            day_high = max(row.open, row.high, row.low, row.close)
            day_low = min(row.open, row.high, row.low, row.close)
            if highest is None:
                if day_low < lowest:
                    record("initial_low", day, day_low, close, f"初始最低值由 {lowest:g} 更新为 {day_low:g}")
                    lowest, low_day, low_close = day_low, day, close
                if day_high >= lowest * params["initial_high_multiple"]:
                    highest = day_high
                    record("cycle_start", day, highest, close,
                           f"最高值 {highest:g} 达到初始最低值 {lowest:g} 的 {params['initial_high_multiple']:g} 倍，开启正式周期")
                    record("high", day, highest, close, f"正式周期最高值初始化为 {highest:g}")
                    record("low", low_day, lowest, low_close, f"正式周期继承初始最低值 {lowest:g}")
                continue

            reset_line = highest * ((100 - params["cycle_reset_drop_percent"]) / 100)
            if day_low <= reset_line:
                record("cycle_reset", day, day_low, close,
                       f"基准最高值 {highest:g}，下跌 {params['cycle_reset_drop_percent']:g}%，阈值 {reset_line:g}，实际最低值 {day_low:g}，结束原周期")
                record("cycle_start", day, day_low, close, f"达到周期切换条件，以最低值 {day_low:g} 开启新周期")
                record("high", day, day_low, close, f"新周期最高值初始化为 {day_low:g}")
                record("low", day, day_low, close, f"新周期最低值初始化为 {day_low:g}")
                highest = lowest = day_low
                warned = False
                continue

            warning_line = highest * ((100 - params["warning_drop_percent"]) / 100)
            if day_low <= warning_line and not warned:
                record("warning", day, day_low, close,
                       f"基准最高值 {highest:g}，下跌 {params['warning_drop_percent']:g}%，预警线 {warning_line:g}，实际最低值 {day_low:g}，本周期首次预警")
                warned = True
            if day_low < lowest:
                record("low", day, day_low, close, f"最低值由 {lowest:g} 更新为 {day_low:g}")
                lowest = day_low
            if day_high > highest:
                record("high", day, day_high, close, f"最高值由 {highest:g} 更新为 {day_high:g}")
                highest = day_high
        return result

    def calculate_and_save(
        self, kline: pd.DataFrame, basic: dict[str, Any], config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        result = self.analyze(kline, basic, config)
        code = result["code"]
        if not code:
            raise ValueError("保存策略结果必须提供股票代码")
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT code FROM stock WHERE code = %s FOR UPDATE", (code,))
                if cursor.fetchone() is None:
                    raise ValueError(f"股票不存在: {code}")
                cursor.execute("DELETE FROM extreme_record WHERE code = %s", (code,))
                if result["records"]:
                    cursor.executemany(
                        """INSERT INTO extreme_record
                           (code, trade_date, record_type, price, close_price, reason)
                           VALUES (%s, %s, %s, %s, %s, %s)""",
                        [(row["code"], row["trade_date"], row["record_type"], row["price"],
                          row["close_price"], row["reason"]) for row in result["records"]],
                    )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return result

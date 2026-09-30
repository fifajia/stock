"""极值策略：跟踪 OHLC 极值、阶段高低点与首次下跌预警。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

from app.strategy.strategies.base import Strategy, StrategyResult


DEFAULT_CONFIG: dict[str, float] = {
    "initial_high_multiple": 2.2,
    "low_update_ratio": 0.30,
    "warning_ratio": 0.65,
}


def parse_config(config: dict[str, Any]) -> dict[str, float]:
    """解析并校验极值策略参数。"""
    result = DEFAULT_CONFIG | {key: float(value) for key, value in config.items()}
    if result["initial_high_multiple"] <= 1:
        raise ValueError("initial_high_multiple 必须大于 1")
    for key in ("low_update_ratio", "warning_ratio"):
        if not 0 < result[key] < 1:
            raise ValueError(f"{key} 必须在 0 和 1 之间")
    return result


def _date_value(value: Any) -> str:
    return value.strftime("%Y-%m-%d") if hasattr(value, "strftime") else str(value)


class ExtremeValueStrategy(Strategy):
    name = "extreme_value"

    def analyze(
        self,
        kline: pd.DataFrame,
        basic: dict[str, Any],
        config: dict[str, Any] | None = None,
    ) -> StrategyResult:
        if kline.empty:
            raise ValueError("极值策略至少需要一条日线数据")
        required = {"trade_date", "open", "high", "low", "close"}
        missing = required - set(kline.columns)
        if missing:
            raise ValueError(f"日线缺少字段: {', '.join(sorted(missing))}")

        params = parse_config(config or {})
        data = kline.sort_values("trade_date").reset_index(drop=True)
        first = data.iloc[0]
        lowest = float(first["open"])
        lowest_date = _date_value(first["trade_date"])
        lowest_close = float(first["close"])
        highest: float | None = None
        highest_date: str | None = None
        initialized_event: dict[str, Any] | None = None
        low_update_events: list[dict[str, Any]] = []
        high_update_events: list[dict[str, Any]] = []
        warning_event: dict[str, Any] | None = None

        for row in data.iloc[1:].itertuples(index=False):
            day = _date_value(row.trade_date)
            close = float(row.close)
            day_high = max(float(row.open), float(row.high), float(row.low), close)
            day_low = min(float(row.open), float(row.high), float(row.low), close)

            if highest is None:
                if day_low < lowest:
                    lowest = day_low
                    lowest_date = day
                    lowest_close = close
                if day_high >= lowest * params["initial_high_multiple"]:
                    highest = day_high
                    highest_date = day
                    initialized_event = {
                        "event": "initialize_high",
                        "date": day,
                        "close": close,
                        "low": {"date": lowest_date, "close": lowest_close, "price": lowest},
                        "high": {"date": day, "close": close, "price": highest},
                    }
                continue

            if day_low <= highest * params["warning_ratio"] and warning_event is None:
                warning_event = {
                    "event": "warning",
                    "date": day,
                    "close": close,
                    "price": day_low,
                    "threshold": highest * params["warning_ratio"],
                }

            if day_low <= highest * params["low_update_ratio"] and day_low < lowest:
                lowest = day_low
                lowest_date = day
                lowest_close = close
                low_update_events.append({"event": "update_low", "date": day, "close": close, "price": lowest})

            if day_high > highest:
                highest = day_high
                highest_date = day
                high_update_events.append({"event": "update_high", "date": day, "close": close, "price": highest})

        metrics = {
            "config": params,
            "initialized": highest is not None,
            "final_low": {"date": lowest_date, "close": lowest_close, "price": lowest},
            "final_high": {"date": highest_date, "price": highest} if highest is not None else None,
            "initialize_event": initialized_event,
            "low_update_events": low_update_events,
            "high_update_events": high_update_events,
            "warning_event": warning_event,
            "recording_rule": "事件仅记录触发日；最终结果记录最终最高值和最低值。",
        }
        return StrategyResult(
            code=str(basic.get("code", "")),
            strategy=self.name,
            signal="warning" if warning_event else "hold",
            threshold=(highest * params["warning_ratio"]) if highest is not None else 0.0,
            direction="below",
            metrics=metrics,
            computed_at=datetime.now(),
        )

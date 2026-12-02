"""策略中心 REST 接口：查询与保存策略运行时配置。"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db.connection import get_connection
from app.strategy.registry import get_definition
from app.collector.datasources.tencent_ws import normalize_code
from app.strategy.strategies.extreme_value import ExtremeValueStrategy, build_display_periods, summarize_records

router = APIRouter(prefix="/api/strategies", tags=["strategies"])


@router.post("/extreme_value/calculate/{code}")
def calculate_extreme(code: str) -> dict[str, Any]:
    try:
        code = normalize_code(code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT params FROM strategy_config WHERE strategy_key = %s", ("extreme_value",))
            config = cursor.fetchone()
            if config is None:
                raise HTTPException(status_code=404, detail="极值策略配置不存在")
            cursor.execute("SELECT trade_date, open, high, low, close FROM stock_daily_kline WHERE code = %s ORDER BY trade_date", (code,))
            rows = cursor.fetchall()
            if not rows:
                raise HTTPException(status_code=400, detail="该股票没有本地日线，请先采集数据")
    finally:
        conn.close()
    params = config["params"]
    if isinstance(params, str):
        params = json.loads(params)
    try:
        ExtremeValueStrategy().calculate_and_save(pd.DataFrame(rows), {"code": code}, params or {})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_extreme_results(code)


@router.get("/extreme_value/results/{code}")
def get_extreme_results(code: str) -> dict[str, Any]:
    try:
        code = normalize_code(code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT trade_date, close FROM stock_daily_kline WHERE code = %s AND close > 0 ORDER BY trade_date", (code,))
            closes = cursor.fetchall()
            dates = {"first_date": closes[0]["trade_date"] if closes else None,
                     "last_date": closes[-1]["trade_date"] if closes else None}
            cursor.execute("SELECT id, trade_date, record_type, price, close_price, reason, recorded_at, cycle_no, is_latest_extreme FROM strategy_extreme_record WHERE code = %s ORDER BY id", (code,))
            rows = cursor.fetchall()
            cursor.execute(
                """SELECT trade_date, qfq_close AS close FROM stock_daily_kline
                   WHERE code = %s AND qfq_close IS NOT NULL ORDER BY trade_date""",
                (code,),
            )
            display_closes = cursor.fetchall()
            config = {}
            if rows and display_closes:
                cursor.execute("SELECT params FROM strategy_config WHERE strategy_key = %s", ("extreme_value",))
                config = (cursor.fetchone() or {}).get("params") or {}
    finally:
        conn.close()
    records = [{**row, "trade_date": str(row["trade_date"]), "price": float(row["price"]),
                "close_price": float(row["close_price"])} for row in rows]
    summary = summarize_records(records, str(dates["first_date"]) if dates["first_date"] else None,
                                str(dates["last_date"]) if dates["last_date"] else None, closes, display_closes)
    if isinstance(config, str):
        config = json.loads(config)
    display_dates = {row["trade_date"] for row in display_closes}
    complete = display_dates.issuperset(row["trade_date"] for row in closes)
    display_periods = build_display_periods(summary, display_closes, config) if complete and display_closes else []
    return {"code": code, "calculated_at": max((row["recorded_at"] for row in rows), default=None),
            "last_close": float(closes[-1]["close"]) if closes else None,
            **summary, "display_periods": display_periods}


class StrategyUpdateRequest(BaseModel):
    enabled: bool = Field(..., description="是否启用")
    params: dict[str, Any] = Field(default_factory=dict, description="策略参数实际值，元数据由代码维护")


def _serialize(row: dict[str, Any]) -> dict[str, Any]:
    definition = get_definition(row["strategy_key"], row)
    config = row.get("params")
    if isinstance(config, str):
        config = json.loads(config)
    return {
        **definition.template(config or {}),
        "enabled": bool(row.get("enabled")),
        "updated_at": row.get("updated_at"),
    }


@router.get("")
def list_strategies() -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT strategy_key, display_name, description, enabled, params, updated_at
                   FROM strategy_config ORDER BY sort_order, strategy_key"""
            )
            return [_serialize(row) for row in cur.fetchall()]
    finally:
        conn.close()


@router.put("/{strategy_key}")
def update_strategy(strategy_key: str, req: StrategyUpdateRequest) -> dict[str, Any]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT strategy_key, display_name, description, enabled, params, updated_at
                   FROM strategy_config WHERE strategy_key = %s""",
                (strategy_key,),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail=f"策略不存在: {strategy_key}")

            definition = get_definition(strategy_key, row)
            try:
                config = definition.validate_config(req.params)
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=f"策略配置无效: {exc}") from exc

            cur.execute(
                """UPDATE strategy_config SET enabled = %s, params = %s, updated_at = %s
                   WHERE strategy_key = %s""",
                (int(req.enabled), json.dumps(config, ensure_ascii=False), datetime.now(), strategy_key),
            )
            cur.execute(
                """SELECT strategy_key, display_name, description, enabled, params, updated_at
                   FROM strategy_config WHERE strategy_key = %s""",
                (strategy_key,),
            )
            updated = cur.fetchone()
        conn.commit()
        return _serialize(updated)
    finally:
        conn.close()

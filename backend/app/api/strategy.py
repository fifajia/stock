"""策略中心 REST 接口：查询与保存策略运行时配置。"""
from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db.connection import get_connection
from app.strategy.registry import get_definition

router = APIRouter(prefix="/api/strategies", tags=["strategies"])


class StrategyUpdateRequest(BaseModel):
    enabled: bool = Field(..., description="是否启用")
    config: dict[str, Any] = Field(default_factory=dict, description="策略配置 JSON")


def _serialize(row: dict[str, Any]) -> dict[str, Any]:
    definition = get_definition(row["strategy_key"], row)
    config = row.get("params")
    if isinstance(config, str):
        config = json.loads(config)
    return {
        "strategy_key": row["strategy_key"],
        "display_name": row.get("display_name") or definition.display_name,
        "description": row.get("description") or definition.description,
        "enabled": bool(row.get("enabled")),
        "config": (definition.default_config | (config or {})),
        "updated_at": row.get("updated_at"),
        "documentation": definition.documentation,
        "editor_template": definition.editor_template,
        "fields": list(definition.fields),
    }


@router.get("")
def list_strategies() -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT strategy_key, display_name, description, enabled, params, updated_at
                   FROM strategy ORDER BY sort_order, strategy_key"""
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
                   FROM strategy WHERE strategy_key = %s""",
                (strategy_key,),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail=f"策略不存在: {strategy_key}")

            definition = get_definition(strategy_key, row)
            try:
                config = definition.validate_config(req.config)
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=f"策略配置无效: {exc}") from exc

            cur.execute(
                """UPDATE strategy SET enabled = %s, params = %s, updated_at = %s
                   WHERE strategy_key = %s""",
                (int(req.enabled), json.dumps(config, ensure_ascii=False), datetime.now(), strategy_key),
            )
            cur.execute(
                """SELECT strategy_key, display_name, description, enabled, params, updated_at
                   FROM strategy WHERE strategy_key = %s""",
                (strategy_key,),
            )
            updated = cur.fetchone()
        conn.commit()
        return _serialize(updated)
    finally:
        conn.close()

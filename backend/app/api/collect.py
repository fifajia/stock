"""采集相关 REST 接口：手动触发采集 / 查询进度 / 同步基础信息。

约定: 所有入参经 pydantic 校验，SQL 一律参数化。
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.collector.service import collector
from app.db.connection import get_connection

router = APIRouter(prefix="/api/collect", tags=["collect"])


class CollectKlineRequest(BaseModel):
    codes: Optional[list[str]] = Field(None, description="股票代码列表（缺省=watchlist 全部启用股票）")
    start: Optional[str] = Field(None, description="起始日期 YYYY-MM-DD（缺省=断点续传）")
    end: Optional[str] = Field(None, description="结束日期 YYYY-MM-DD（缺省=今天）")
    force: bool = Field(False, description="true=从 2019-01-01 全量重拉")


class CollectBasicRequest(BaseModel):
    codes: Optional[list[str]] = Field(None, description="股票代码列表（缺省=watchlist 全部）")


@router.post("/kline")
def trigger_collect(req: CollectKlineRequest) -> dict:
    """触发日线采集（同步执行；量大时前端轮询任务进度）。"""
    try:
        return collector.collect_all(codes=req.codes, start=req.start, end=req.end, force=req.force)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"采集失败: {e}") from e


@router.get("/progress")
def list_progress() -> list[dict]:
    """查询全部采集进度（含断点日期，用于前端展示增量状态）。"""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT p.*, COALESCE(s.name, '') AS name
                   FROM collect_progress p
                   LEFT JOIN stock s ON s.code = p.code
                   ORDER BY p.code"""
            )
            return cur.fetchall()
    finally:
        conn.close()


@router.get("/tasks")
def list_tasks(limit: int = 20) -> list[dict]:
    """查询最近的任务记录（前端轮询进度）。"""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM task_record ORDER BY started_at DESC LIMIT %s", (limit,)
            )
            return cur.fetchall()
    finally:
        conn.close()


@router.post("/basic")
def trigger_basic(req: CollectBasicRequest) -> dict:
    """同步股票基础信息（缺省=watchlist 全部）。"""
    try:
        return collector.sync_basic_all(codes=req.codes)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"基础信息同步失败: {e}") from e

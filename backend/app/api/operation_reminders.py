"""操作提醒列表和人工确认。"""
from datetime import timezone
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.collector.datasources.tencent_ws import normalize_code
from app.core.auth import User, current_user, utcnow
from app.db.connection import get_connection

router = APIRouter(prefix="/api/operation-reminders", tags=["operation-reminders"])

Status = Literal["pending", "completed", "ignored"]
ReminderType = Literal["warning_sell", "rebuy", "clear_sell"]

SELECT_REMINDER = """SELECT r.*, s.name AS stock_name, u.username AS confirmed_username,
                            COALESCE(q.qfq_close, r.price) AS display_price
                     FROM reminder_operation r
                     LEFT JOIN stock_info s ON s.code = r.code
                     LEFT JOIN stock_daily_kline q ON q.code = r.code AND q.trade_date = r.trade_date
                     LEFT JOIN user_account u ON u.id = r.confirmed_by"""
FILTERS = """ WHERE (%s IS NULL OR r.status = %s)
               AND (%s IS NULL OR r.reminder_type = %s)
               AND (%s IS NULL OR r.code = %s)"""


def serialize(row: dict[str, Any]) -> dict[str, Any]:
    result = {**row, "trade_date": str(row["trade_date"])}
    result["price"] = float(result.pop("display_price"))
    for field in ("created_at", "confirmed_at"):
        value = row[field]
        result[field] = value.replace(tzinfo=timezone.utc).isoformat() if value else None
    return result


@router.get("")
def list_reminders(
    status: Status | None = None, reminder_type: ReminderType | None = None,
    code: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    if code:
        try:
            code = normalize_code(code)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    else:
        code = None
    params = (status, status, reminder_type, reminder_type, code, code)
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS total FROM reminder_operation r" + FILTERS, params)
            total = cursor.fetchone()["total"]
            cursor.execute("SELECT COUNT(*) AS pending_count FROM reminder_operation WHERE status = %s", ("pending",))
            pending_count = cursor.fetchone()["pending_count"]
            cursor.execute(SELECT_REMINDER + FILTERS + " ORDER BY r.trade_date DESC, r.id DESC LIMIT %s OFFSET %s",
                           (*params, page_size, (page - 1) * page_size))
            items = [serialize(row) for row in cursor.fetchall()]
        return {"items": items, "total": total, "pending_count": pending_count,
                "page": page, "page_size": page_size}
    finally:
        conn.close()


class ConfirmationRequest(BaseModel):
    status: Literal["completed", "ignored"]


class BatchConfirmationRequest(ConfirmationRequest):
    ids: list[Annotated[int, Field(strict=True, gt=0)]] = Field(min_length=1, max_length=100)


@router.get("/pending-count")
def pending_count() -> dict[str, int]:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS pending_count FROM reminder_operation WHERE status = %s", ("pending",))
            return cursor.fetchone()
    finally:
        conn.close()


@router.patch("/status")
def confirm_reminders(req: BatchConfirmationRequest,
                      user: User = Depends(current_user)) -> dict[str, Any]:
    ids = sorted(set(req.ids))
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            for reminder_id in ids:
                cursor.execute("SELECT id, status FROM reminder_operation WHERE id = %s FOR UPDATE", (reminder_id,))
                row = cursor.fetchone()
                if row is None:
                    raise HTTPException(status_code=404, detail="所选提醒中有记录不存在，请刷新列表")
                if row["status"] != "pending":
                    raise HTTPException(status_code=409, detail="所选提醒中有记录已处理，本次未修改任何记录，请刷新列表")
            confirmed_at = utcnow()
            cursor.executemany(
                """UPDATE reminder_operation SET status = %s, confirmed_by = %s, confirmed_at = %s
                   WHERE id = %s AND status = %s""",
                [(req.status, user.id, confirmed_at, reminder_id, "pending") for reminder_id in ids],
            )
        conn.commit()
        return {"ids": ids, "status": req.status, "updated": len(ids),
                "confirmed_at": confirmed_at.replace(tzinfo=timezone.utc).isoformat()}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.patch("/{reminder_id}/status")
def confirm_reminder(reminder_id: int, req: ConfirmationRequest,
                     user: User = Depends(current_user)) -> dict[str, Any]:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """UPDATE reminder_operation SET status = %s, confirmed_by = %s, confirmed_at = %s
                   WHERE id = %s AND status = %s""",
                (req.status, user.id, utcnow(), reminder_id, "pending"),
            )
            changed = cursor.rowcount
            cursor.execute(SELECT_REMINDER + " WHERE r.id = %s", (reminder_id,))
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="提醒不存在")
            if not changed:
                raise HTTPException(status_code=409, detail="该提醒已处理，请刷新列表")
        conn.commit()
        return serialize(row)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

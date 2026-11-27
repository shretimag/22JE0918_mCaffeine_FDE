from __future__ import annotations
import uuid
from datetime import datetime, timezone
from fastapi import HTTPException, status
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import POAuditLog, PurchaseOrder, User
from app.security import assert_can_decide_po
from app.services.validator import validate_po_data


def append_audit_log(
    db: AsyncSession,
    *,
    po_id: uuid.UUID,
    actor_id: uuid.UUID,
    action: str,
    remark: str | None = None,
) -> POAuditLog:
    entry = POAuditLog(
        po_id=po_id,
        actor_id=actor_id,
        action=action,
        remark=remark,
    )
    db.add(entry)
    return entry


async def transition_submit_po(
    db: AsyncSession,
    *,
    po: PurchaseOrder,
    user: User,
) -> PurchaseOrder:
    if po.created_by != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found.")

    if po.status not in ("DRAFT", "REJECTED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot submit a Purchase Order in '{po.status}' status.",
        )

    items_payload = [
        {
            "quantity": item.quantity,
            "unit_price_paise": item.unit_price_paise,
            "line_total_paise": item.line_total_paise,
        }
        for item in po.line_items
    ]
    report = await validate_po_data(
        db,
        po_id=po.id,
        po_number=po.po_number,
        po_date=po.po_date,
        vendor_name=po.vendor_name,
        document_total_paise=po.document_total_paise,
        line_items=items_payload,
    )
    if not report.is_valid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Please fix validation errors before submitting.",
                "errors": [e.model_dump() for e in report.errors],
            },
        )

    audit_action = "RESUBMITTED" if po.status == "REJECTED" else "SUBMITTED"
    po.status = "SUBMITTED"
    po.calculated_total_paise = report.calculated_total_paise
    po.updated_at = datetime.now(timezone.utc)
    append_audit_log(db, po_id=po.id, actor_id=user.id, action=audit_action)
    await db.commit()
    return po


async def transition_approve_po(
    db: AsyncSession,
    *,
    po: PurchaseOrder,
    user: User,
) -> None:
    assert_can_decide_po(po, user)

    now = datetime.now(timezone.utc)
    stmt = (
        update(PurchaseOrder)
        .where(
            PurchaseOrder.id == po.id,
            PurchaseOrder.status == "SUBMITTED",
            PurchaseOrder.created_by != user.id,
        )
        .values(status="APPROVED", updated_at=now)
    )
    result = await db.execute(stmt)
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Purchase order cannot be approved (it must be SUBMITTED and not already decided).",
        )

    append_audit_log(db, po_id=po.id, actor_id=user.id, action="APPROVED")
    await db.commit()


async def transition_reject_po(
    db: AsyncSession,
    *,
    po: PurchaseOrder,
    user: User,
    remark: str,
) -> None:
    assert_can_decide_po(po, user)

    now = datetime.now(timezone.utc)
    stmt = (
        update(PurchaseOrder)
        .where(
            PurchaseOrder.id == po.id,
            PurchaseOrder.status == "SUBMITTED",
            PurchaseOrder.created_by != user.id,
        )
        .values(status="REJECTED", updated_at=now)
    )
    result = await db.execute(stmt)
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Purchase order cannot be rejected (it must be SUBMITTED and not already decided).",
        )

    append_audit_log(db, po_id=po.id, actor_id=user.id, action="REJECTED", remark=remark)
    await db.commit()

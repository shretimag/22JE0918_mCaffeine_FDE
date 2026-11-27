from __future__ import annotations
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.database import get_db
from app.models import POAuditLog, POLineItem, PurchaseOrder, User
from app.schemas import (
    AuditLogOut,
    LineItemOut,
    PODetailOut,
    POSummaryOut,
    POUpdateRequest,
    RejectRequest,
)
from app.security import get_current_user, require_approver, require_creator
from app.services.validator import validate_po_data
from app.services.workflow import (
    append_audit_log,
    transition_approve_po,
    transition_reject_po,
    transition_submit_po,
)
from app.storage import generate_signed_pdf_url, upload_pdf_to_storage

router = APIRouter(prefix="/api/pos", tags=["purchase-orders"])


async def _load_po_with_relations(db: AsyncSession, po_id: uuid.UUID) -> PurchaseOrder | None:
    stmt = (
        select(PurchaseOrder)
        .options(
            selectinload(PurchaseOrder.creator),
            selectinload(PurchaseOrder.line_items),
            selectinload(PurchaseOrder.audit_logs).selectinload(POAuditLog.actor),
        )
        .where(PurchaseOrder.id == po_id)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


def _assert_can_view_po(po: PurchaseOrder, user: User) -> None:
    if po.created_by == user.id:
        return
    if user.is_approver and po.status in ("SUBMITTED", "APPROVED", "REJECTED"):
        return
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found.")


async def _serialize_po_detail(db: AsyncSession, po: PurchaseOrder) -> PODetailOut:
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
    return PODetailOut(
        id=po.id,
        po_number=po.po_number,
        po_date=po.po_date,
        vendor_name=po.vendor_name,
        document_total_paise=po.document_total_paise,
        calculated_total_paise=po.calculated_total_paise,
        status=po.status,
        extraction_method=po.extraction_method,
        created_by=po.created_by,
        creator_username=po.creator.username,
        created_at=po.created_at,
        updated_at=po.updated_at,
        has_pdf=bool(po.pdf_storage_path),
        line_items=[LineItemOut.model_validate(item) for item in po.line_items],
        audit_logs=[
            AuditLogOut(
                id=log.id,
                actor_id=log.actor_id,
                actor_username=log.actor.username,
                action=log.action,
                remark=log.remark,
                created_at=log.created_at,
            )
            for log in po.audit_logs
        ],
        validation=report,
    )


@router.post("/manual", response_model=PODetailOut, status_code=status.HTTP_201_CREATED)
async def create_manual_po(
    user: User = Depends(require_creator),
    db: AsyncSession = Depends(get_db),
):
    temp_po_num = f"DRAFT-UNASSIGNED-{uuid.uuid4().hex[:8].upper()}"
    po = PurchaseOrder(
        po_number=temp_po_num,
        status="DRAFT",
        extraction_method="manual",
        created_by=user.id,
    )
    db.add(po)
    await db.flush()
    append_audit_log(db, po_id=po.id, actor_id=user.id, action="CREATED", remark="Manual entry draft")
    await db.commit()

    loaded = await _load_po_with_relations(db, po.id)
    return await _serialize_po_detail(db, loaded)


@router.post("/upload", response_model=PODetailOut, status_code=status.HTTP_201_CREATED)
async def upload_po_pdf(
    file: UploadFile = File(...),
    user: User = Depends(require_creator),
    db: AsyncSession = Depends(get_db),
):
    raw_bytes = await file.read()
    if len(raw_bytes) == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")
    if len(raw_bytes) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="PDF file exceeds the 5 MB size limit.",
        )
    if not raw_bytes.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file format. Only PDF files (%PDF-) are accepted.",
        )

    storage_path = await upload_pdf_to_storage(raw_bytes, file.filename or "po.pdf")

    # Step 3 will plug pdf_extractor.extract_po_from_pdf() here.
    temp_po_num = f"DRAFT-UNASSIGNED-{uuid.uuid4().hex[:8].upper()}"
    po = PurchaseOrder(
        po_number=temp_po_num,
        status="DRAFT",
        extraction_method="text_layer",
        pdf_storage_path=storage_path,
        created_by=user.id,
    )
    db.add(po)
    await db.flush()
    append_audit_log(
        db,
        po_id=po.id,
        actor_id=user.id,
        action="CREATED",
        remark=f"Uploaded PDF: {file.filename or 'document.pdf'}",
    )
    await db.commit()

    loaded = await _load_po_with_relations(db, po.id)
    return await _serialize_po_detail(db, loaded)


@router.get("", response_model=list[POSummaryOut])
async def list_pos(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(PurchaseOrder)
        .options(selectinload(PurchaseOrder.creator))
        .order_by(PurchaseOrder.updated_at.desc())
    )

    if user.is_creator and user.is_approver:
        stmt = stmt.where(
            or_(
                PurchaseOrder.created_by == user.id,
                PurchaseOrder.status.in_(("SUBMITTED", "APPROVED", "REJECTED")),
            )
        )
    elif user.is_approver:
        stmt = stmt.where(PurchaseOrder.status.in_(("SUBMITTED", "APPROVED", "REJECTED")))
    else:
        stmt = stmt.where(PurchaseOrder.created_by == user.id)

    result = await db.execute(stmt)
    pos = result.scalars().all()
    return [
        POSummaryOut(
            id=p.id,
            po_number=p.po_number,
            po_date=p.po_date,
            vendor_name=p.vendor_name,
            document_total_paise=p.document_total_paise,
            calculated_total_paise=p.calculated_total_paise,
            status=p.status,
            extraction_method=p.extraction_method,
            created_by=p.created_by,
            creator_username=p.creator.username,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )
        for p in pos
    ]


@router.get("/{po_id}", response_model=PODetailOut)
async def get_po_detail(
    po_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    po = await _load_po_with_relations(db, po_id)
    if not po:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found.")
    _assert_can_view_po(po, user)
    return await _serialize_po_detail(db, po)


@router.put("/{po_id}", response_model=PODetailOut)
async def update_po(
    po_id: uuid.UUID,
    payload: POUpdateRequest,
    user: User = Depends(require_creator),
    db: AsyncSession = Depends(get_db),
):
    po = await _load_po_with_relations(db, po_id)
    if not po or po.created_by != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found.")

    if po.status not in ("DRAFT", "REJECTED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Purchase order cannot be edited while in '{po.status}' status.",
        )

    po.po_number = payload.po_number
    po.po_date = payload.po_date
    po.vendor_name = payload.vendor_name.strip() if payload.vendor_name else None
    po.document_total_paise = payload.document_total_paise

    po.line_items.clear()
    await db.flush()

    calc_total = 0
    for idx, item_in in enumerate(payload.line_items):
        po.line_items.append(
            POLineItem(
                line_order=idx + 1,
                sku=item_in.sku.strip() if item_in.sku else None,
                description=item_in.description.strip() if item_in.description else None,
                quantity=item_in.quantity,
                unit_price_paise=item_in.unit_price_paise,
                line_total_paise=item_in.line_total_paise,
            )
        )
        calc_total += item_in.line_total_paise

    po.calculated_total_paise = calc_total
    po.updated_at = datetime.now(timezone.utc)

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="PO number already exists.",
        )

    reloaded = await _load_po_with_relations(db, po.id)
    return await _serialize_po_detail(db, reloaded)


@router.post("/{po_id}/submit", response_model=PODetailOut)
async def submit_po(
    po_id: uuid.UUID,
    user: User = Depends(require_creator),
    db: AsyncSession = Depends(get_db),
):
    po = await _load_po_with_relations(db, po_id)
    if not po or po.created_by != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found.")

    await transition_submit_po(db, po=po, user=user)
    reloaded = await _load_po_with_relations(db, po.id)
    return await _serialize_po_detail(db, reloaded)


@router.post("/{po_id}/approve", response_model=PODetailOut)
async def approve_po(
    po_id: uuid.UUID,
    user: User = Depends(require_approver),
    db: AsyncSession = Depends(get_db),
):
    po = await _load_po_with_relations(db, po_id)
    if not po:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found.")

    await transition_approve_po(db, po=po, user=user)
    db.expire_all()
    reloaded = await _load_po_with_relations(db, po_id)
    return await _serialize_po_detail(db, reloaded)


@router.post("/{po_id}/reject", response_model=PODetailOut)
async def reject_po(
    po_id: uuid.UUID,
    payload: RejectRequest,
    user: User = Depends(require_approver),
    db: AsyncSession = Depends(get_db),
):
    po = await _load_po_with_relations(db, po_id)
    if not po:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found.")

    await transition_reject_po(db, po=po, user=user, remark=payload.remark)
    db.expire_all()
    reloaded = await _load_po_with_relations(db, po_id)
    return await _serialize_po_detail(db, reloaded)


@router.get("/{po_id}/pdf-url")
async def get_po_pdf_url(
    po_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    po = await _load_po_with_relations(db, po_id)
    if not po:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found.")
    _assert_can_view_po(po, user)

    if not po.pdf_storage_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No PDF document is attached to this Purchase Order.",
        )

    signed_url = await generate_signed_pdf_url(po.pdf_storage_path, expires_in=300)
    return {"url": signed_url, "expires_in_seconds": 300}

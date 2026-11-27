from __future__ import annotations
import re
import uuid
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PurchaseOrder
from app.schemas import ValidationIssue, ValidationReport

DUP_SUFFIX_RE = re.compile(r"(?:__DUP__[A-Za-z0-9]+|\s*\(DUP-[A-Za-z0-9]+\))$", re.IGNORECASE)


def normalize_po_number_for_check(raw: Optional[str]) -> str:
    if not raw:
        return ""
    cleaned = raw.strip()
    if cleaned.startswith("DRAFT-UNASSIGNED-"):
        return ""
    return DUP_SUFFIX_RE.sub("", cleaned).strip()


async def validate_po_data(
    db: AsyncSession,
    *,
    po_id: Optional[uuid.UUID],
    po_number: Optional[str],
    po_date: Optional[date],
    vendor_name: Optional[str],
    document_total_paise: Optional[int],
    line_items: List[Dict[str, Any]],
) -> ValidationReport:
    errors: List[ValidationIssue] = []

    clean_po_num = normalize_po_number_for_check(po_number)
    if not clean_po_num:
        errors.append(
            ValidationIssue(
                field="po_number",
                code="REQUIRED_FIELD",
                message="PO Number is required.",
            )
        )
    else:
        stmt = select(PurchaseOrder.id).where(
            or_(
                func.lower(PurchaseOrder.po_number) == clean_po_num.lower(),
                func.lower(PurchaseOrder.po_number).like(f"{clean_po_num.lower()}__dup__%"),
                func.lower(PurchaseOrder.po_number).like(f"{clean_po_num.lower()} (dup-%"),
            )
        )
        if po_id is not None:
            stmt = stmt.where(PurchaseOrder.id != po_id)
        existing = await db.execute(stmt)
        if existing.first() is not None:
            errors.append(
                ValidationIssue(
                    field="po_number",
                    code="DUPLICATE_PO",
                    message="PO number already exists.",
                )
            )

    if po_date is None:
        errors.append(
            ValidationIssue(
                field="po_date",
                code="REQUIRED_FIELD",
                message="PO Date is required.",
            )
        )

    if not vendor_name or not vendor_name.strip():
        errors.append(
            ValidationIssue(
                field="vendor_name",
                code="REQUIRED_FIELD",
                message="Vendor Name is required.",
            )
        )

    if document_total_paise is None or document_total_paise <= 0:
        errors.append(
            ValidationIssue(
                field="document_total_paise",
                code="REQUIRED_FIELD",
                message="Printed PO Total must be greater than ₹0.00.",
            )
        )

    calculated_total_paise = 0
    if not line_items:
        line_items_status = "not_checked"
        errors.append(
            ValidationIssue(
                field="line_items",
                code="NO_LINE_ITEMS",
                message="Line items not checked — add at least one line item before submitting.",
            )
        )
    else:
        line_items_status = "checked"
        for idx, item in enumerate(line_items):
            qty = Decimal(str(item.get("quantity", 0)))
            unit_paise = int(item.get("unit_price_paise", 0))
            line_paise = int(item.get("line_total_paise", 0))
            calculated_total_paise += line_paise

            if qty <= 0:
                errors.append(
                    ValidationIssue(
                        field=f"line_items.{idx}.quantity",
                        code="INVALID_QUANTITY",
                        message=f"Row {idx + 1}: Quantity must be positive.",
                    )
                )
            if unit_paise <= 0:
                errors.append(
                    ValidationIssue(
                        field=f"line_items.{idx}.unit_price_paise",
                        code="INVALID_UNIT_PRICE",
                        message=f"Row {idx + 1}: Unit price must be positive.",
                    )
                )
            if line_paise <= 0:
                errors.append(
                    ValidationIssue(
                        field=f"line_items.{idx}.line_total_paise",
                        code="INVALID_LINE_TOTAL",
                        message=f"Row {idx + 1}: Line total must be positive.",
                    )
                )
            elif qty > 0 and unit_paise > 0:
                expected_paise = int(
                    (qty * Decimal(unit_paise)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
                )
                if abs(expected_paise - line_paise) > 100:
                    errors.append(
                        ValidationIssue(
                            field=f"line_items.{idx}.line_total_paise",
                            code="LINE_MATH_MISMATCH",
                            message=f"Row {idx + 1}: Quantity × Unit Price does not match Line Total (within ₹1).",
                        )
                    )

        if (
            document_total_paise is not None
            and document_total_paise > 0
            and abs(calculated_total_paise - document_total_paise) > 100
        ):
            errors.append(
                ValidationIssue(
                    field="document_total_paise",
                    code="PO_MATH_MISMATCH",
                    message="Sum of line items does not match the printed PO total (within ₹1).",
                )
            )

    totals_match = (
        len(line_items) > 0
        and document_total_paise is not None
        and document_total_paise > 0
        and abs(calculated_total_paise - document_total_paise) <= 100
    )

    return ValidationReport(
        is_valid=len(errors) == 0,
        errors=errors,
        line_items_status=line_items_status,
        calculated_total_paise=calculated_total_paise,
        totals_match=totals_match,
    )

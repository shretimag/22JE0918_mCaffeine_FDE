from __future__ import annotations
import uuid
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import PurchaseOrder
from app.schemas import ValidationIssue, ValidationReport

PAISE_TOLERANCE = 100  # ₹1.00 = 100 paise


async def validate_po_data(
    db: AsyncSession,
    *,
    po_id: uuid.UUID | None,
    po_number: str | None,
    po_date: date | None,
    vendor_name: str | None,
    document_total_paise: int | None,
    line_items: list[dict],
) -> ValidationReport:
    errors: list[ValidationIssue] = []

    # 1. Required fields check
    clean_po_num = (po_number or "").strip()
    if not clean_po_num or clean_po_num.startswith("DRAFT-UNASSIGNED-"):
        errors.append(
            ValidationIssue(
                field="po_number",
                code="REQUIRED_FIELD",
                message="PO Number is required.",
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
    if not (vendor_name or "").strip():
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
                message="PO Total must be present and greater than ₹0.",
            )
        )

    # 2 & 3. Line items: valid numbers + line maths (qty * unit_price == line_total within ₹1)
    calculated_total_paise = 0
    for idx, item in enumerate(line_items):
        qty = Decimal(str(item.get("quantity", 0)))
        unit_price = int(item.get("unit_price_paise", 0))
        line_total = int(item.get("line_total_paise", 0))

        if qty <= 0:
            errors.append(
                ValidationIssue(
                    field=f"line_items.{idx}.quantity",
                    code="INVALID_NUMBER",
                    message=f"Row {idx + 1}: Quantity must be greater than 0.",
                )
            )
        if unit_price <= 0:
            errors.append(
                ValidationIssue(
                    field=f"line_items.{idx}.unit_price_paise",
                    code="INVALID_NUMBER",
                    message=f"Row {idx + 1}: Unit price must be greater than ₹0.",
                )
            )

        expected_line_paise = int(
            (qty * Decimal(unit_price)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        )
        if abs(expected_line_paise - line_total) > PAISE_TOLERANCE:
            errors.append(
                ValidationIssue(
                    field=f"line_items.{idx}.line_total_paise",
                    code="LINE_MATH_MISMATCH",
                    message=(
                        f"Row {idx + 1}: Qty × Unit Price (₹{expected_line_paise / 100:,.2f}) "
                        f"does not match Line Total (₹{line_total / 100:,.2f})."
                    ),
                )
            )
        calculated_total_paise += line_total

    # 4. PO maths check
    if len(line_items) == 0:
        line_items_status = "not_checked"
        totals_match = False
        errors.append(
            ValidationIssue(
                field="line_items",
                code="LINE_ITEMS_NOT_CHECKED",
                message="Line items not checked: add at least one line item before submitting.",
            )
        )
    else:
        line_items_status = "checked"
        if document_total_paise is not None:
            totals_match = abs(calculated_total_paise - document_total_paise) <= PAISE_TOLERANCE
            if not totals_match:
                errors.append(
                    ValidationIssue(
                        field="document_total_paise",
                        code="PO_MATH_MISMATCH",
                        message=(
                            f"Line items sum to ₹{calculated_total_paise / 100:,.2f}, "
                            f"which does not match PO Total ₹{document_total_paise / 100:,.2f}."
                        ),
                    )
                )
        else:
            totals_match = False

    # 5. Duplicate PO check (across all statuses and creators, without leaking details)
    if clean_po_num and not clean_po_num.startswith("DRAFT-UNASSIGNED-"):
        stmt = select(PurchaseOrder.id).where(
            func.lower(PurchaseOrder.po_number) == clean_po_num.lower()
        )
        if po_id is not None:
            stmt = stmt.where(PurchaseOrder.id != po_id)
        dup_result = await db.execute(stmt)
        if dup_result.scalar_one_or_none() is not None:
            errors.append(
                ValidationIssue(
                    field="po_number",
                    code="DUPLICATE_PO",
                    message="PO number already exists.",
                )
            )

    return ValidationReport(
        is_valid=len(errors) == 0,
        errors=errors,
        line_items_status=line_items_status,
        calculated_total_paise=calculated_total_paise,
        totals_match=totals_match,
    )

from __future__ import annotations
from datetime import date
from decimal import Decimal
import pytest
from httpx import AsyncClient

from app.services.normalizers import parse_money_to_paise, parse_po_date, parse_quantity
from app.services.pdf_extractor import is_text_layer_readable, parse_po_text


def test_currency_and_date_normalizers():
    # Indian & plain currency formats -> exact integer paise
    assert parse_money_to_paise("₹1,24,500.00") == 12450000
    assert parse_money_to_paise("Rs. 124500") == 12450000
    assert parse_money_to_paise("INR 1,24,500") == 12450000
    assert parse_money_to_paise("124,500") == 12450000

    # Quantities with commas
    assert parse_quantity("1,200") == Decimal("1200")
    assert parse_quantity("12.500") == Decimal("12.500")

    # Day-month-year date variants -> ISO date
    assert parse_po_date("15-11-2026") == date(2026, 11, 15)
    assert parse_po_date("20.11.2026") == date(2026, 11, 20)
    assert parse_po_date("22/11/2026") == date(2026, 11, 22)
    assert parse_po_date("15 Nov 2026") == date(2026, 11, 15)


def test_garbled_text_layer_detected_as_unreadable():
    garbled = (
        "×¸÷ ¿«°×¦¶ U«¿¦®¸÷¿°§¯ ×C±¿§¨°¤¤¦ ¶÷¯°·¨¨¸ «¬¬Y¶\n"
        "·A÷¤¶T¨© ¯±¶§® ´¸÷ ÷¶©®®«×¶T¦¦ ¯¶»«C »§¬§ ¸¦´©©K¿©¤´"
    )
    assert is_text_layer_readable(garbled) is False


def test_parse_sample_1_and_sample_4_layouts():
    sample1_text = """
    PEP BRANDS PVT. LTD.
    PURCHASE ORDER
    PO Number : PO-2026-001
    Vendor : ABC Industries
    PO Date : 15-11-2026
    MC-001 Body Wash 200ml 500 ₹120.00 ₹60,000.00
    MC-014 Coffee Face Scrub 100g 300 ₹95.00 ₹28,500.00
    HY-203 Sunscreen SPF50 50ml 200 ₹180.00 ₹36,000.00
    MC-027 Coffee Body Scrub with Arabica Extract and Walnut Shell 250g 150 ₹210.00 ₹31,500.00
    HY-118 Vitamin C Face Serum 30ml 400 ₹245.50 ₹98,200.00
    PO TOTAL : ₹2,54,200.00
    """
    assert is_text_layer_readable(sample1_text) is True
    parsed1 = parse_po_text(sample1_text)
    assert parsed1.po_number == "PO-2026-001"
    assert parsed1.po_date == date(2026, 11, 15)
    assert parsed1.vendor_name == "ABC Industries"
    assert parsed1.document_total_paise == 25420000
    assert len(parsed1.line_items) == 5

    # Sample 4 OCR layout with Sr. column, Purchase Order No., Order Date, SUPPLIER, Grand Total Rs.
    sample4_ocr = """
    PEP BRANDS
    PURCHASE ORDER
    Purchase Order No.
    PO-2026-005
    Order Date
    22/11/2026
    SUPPLIER
    Green Leaf Naturals
    1 HY-305 Niacinamide Face Toner 150ml 600 88.00 52,800.00
    2 HY-311 Ceramide Moisturiser 50g 450 132.00 59,400.00
    3 MC-042 Coffee Lip Balm 4.5g 1,200 28.50 34,200.00
    4 HY-320 Hyaluronic Sheet Mask 25ml 1,000 45.00 45,000.00
    Grand Total Rs. 1,91,400.00
    """
    assert is_text_layer_readable(sample4_ocr) is True
    parsed4 = parse_po_text(sample4_ocr, method="ocr")
    assert parsed4.po_number == "PO-2026-005"
    assert parsed4.po_date == date(2026, 11, 22)
    assert parsed4.vendor_name == "Green Leaf Naturals"
    assert parsed4.document_total_paise == 19140000
    assert len(parsed4.line_items) == 4


@pytest.mark.asyncio
async def test_validation_checks_mismatch_no_lines_and_duplicate(client: AsyncClient):
    await client.post("/api/auth/login", json={"username": "creator1", "password": "Password@123"})

    # 1. Sample 2 scenario: line items sum to ₹1,24,500 but printed total is ₹1,42,500
    po2_id = (await client.post("/api/pos/manual")).json()["id"]
    mismatch_res = await client.put(
        f"/api/pos/{po2_id}",
        json={
            "po_number": "PO-2026-003",
            "po_date": "2026-11-20",
            "vendor_name": "XYZ Cosmetics LLP",
            "document_total_paise": 14250000,
            "line_items": [
                {"sku": "MC-001", "description": "Body Wash 200ml", "quantity": 500, "unit_price_paise": 12000, "line_total_paise": 6000000},
                {"sku": "MC-014", "description": "Coffee Face Scrub 100g", "quantity": 300, "unit_price_paise": 9500, "line_total_paise": 2850000},
                {"sku": "HY-203", "description": "Sunscreen SPF50 50ml", "quantity": 200, "unit_price_paise": 18000, "line_total_paise": 3600000},
            ],
        },
    )
    data2 = mismatch_res.json()
    assert data2["validation"]["is_valid"] is False
    assert any(err["code"] == "PO_MATH_MISMATCH" for err in data2["validation"]["errors"])
    assert (await client.post(f"/api/pos/{po2_id}/submit")).status_code == 422

    # Fix PO-2026-003 total to ₹1,24,500 and submit successfully
    await client.put(
        f"/api/pos/{po2_id}",
        json={
            "po_number": "PO-2026-003",
            "po_date": "2026-11-20",
            "vendor_name": "XYZ Cosmetics LLP",
            "document_total_paise": 12450000,
            "line_items": [
                {"sku": "MC-001", "description": "Body Wash 200ml", "quantity": 500, "unit_price_paise": 12000, "line_total_paise": 6000000},
                {"sku": "MC-014", "description": "Coffee Face Scrub 100g", "quantity": 300, "unit_price_paise": 9500, "line_total_paise": 2850000},
                {"sku": "HY-203", "description": "Sunscreen SPF50 50ml", "quantity": 200, "unit_price_paise": 18000, "line_total_paise": 3600000},
            ],
        },
    )
    assert (await client.post(f"/api/pos/{po2_id}/submit")).status_code == 200

    # 2. Empty line items check -> "not_checked" (never passes silently)
    await client.post("/api/auth/login", json={"username": "creator2", "password": "Password@123"})
    po3_id = (await client.post("/api/pos/manual")).json()["id"]
    empty_lines_res = await client.put(
        f"/api/pos/{po3_id}",
        json={
            "po_number": "PO-2026-NEW",
            "po_date": "2026-11-20",
            "vendor_name": "XYZ Cosmetics LLP",
            "document_total_paise": 12450000,
            "line_items": [],
        },
    )
    assert empty_lines_res.status_code == 200
    assert empty_lines_res.json()["validation"]["line_items_status"] == "not_checked"

    # 3. Sample 3 scenario: creator2 tries to save duplicate PO-2026-003 -> 409 without leaking creator1
    dup_res = await client.put(
        f"/api/pos/{po3_id}",
        json={
            "po_number": "PO-2026-003",
            "po_date": "2026-11-20",
            "vendor_name": "XYZ Cosmetics LLP",
            "document_total_paise": 12450000,
            "line_items": [],
        },
    )
    assert dup_res.status_code == 409
    assert dup_res.json()["detail"] == "PO number already exists."
    assert "creator1" not in dup_res.text

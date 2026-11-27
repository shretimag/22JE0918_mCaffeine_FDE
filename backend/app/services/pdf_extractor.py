from __future__ import annotations
import io
import logging
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import List, Optional, Tuple

import pdfplumber

from app.config import settings
from app.services.normalizers import parse_money_to_paise, parse_po_date, parse_quantity

logger = logging.getLogger("mcaffeine_po.extractor")

DOMAIN_KEYWORDS = (
    "purchase order",
    "po number",
    "p.o.",
    "order no",
    "order date",
    "po date",
    "vendor",
    "supplier",
    "qty",
    "quantity",
    "unit price",
    "rate",
    "amount",
    "total",
    "sku",
    "description",
)

PO_NUMBER_PATTERNS = (
    re.compile(r"(?:Purchase\s*Order\s*No\.?|PO\s*Number|P\.?\s*O\.?\s*#|Order\s*No\.?)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/]{2,40})", re.IGNORECASE),
)

PO_DATE_PATTERNS = (
    re.compile(
        r"(?:PO\s*Date|Order\s*Date|Date)\s*[:\-]?\s*(\d{1,2}[-/.]\d{1,2}[-/.]\d{4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}|\d{4}-\d{2}-\d{2})",
        re.IGNORECASE,
    ),
)

VENDOR_INLINE_RE = re.compile(r"^(?:Vendor|Supplier)\s*[:\-]\s*(.+)$", re.IGNORECASE)

TOTAL_LINE_RE = re.compile(
    r"(?:PO\s*TOTAL|Grand\s*Total|Total\s*Amount)\s*[:\-]?\s*(?:(?:₹|rs\.?|inr)\s*)?([0-9][0-9,]*(?:\.[0-9]{1,2})?)",
    re.IGNORECASE,
)

# Matches text rows like:
# MC-001 Body Wash 200ml 500 ₹120.00 ₹60,000.00
# 1 HY-305 Niacinamide Face Toner 150ml 600 88.00 52,800.00
TEXT_LINE_ITEM_RE = re.compile(
    r"^(?:\d+\s+)?"
    r"([A-Z]{2,5}[-/]\d{2,6})\s+"
    r"(.+?)\s+"
    r"([0-9,]+(?:\.[0-9]+)?)\s+"
    r"(?:(?:₹|rs\.?|inr)\s*)?([0-9,]+(?:\.[0-9]{1,2})?)\s+"
    r"(?:(?:₹|rs\.?|inr)\s*)?([0-9,]+(?:\.[0-9]{1,2})?)$",
    re.IGNORECASE,
)


@dataclass
class ExtractedLineItem:
    sku: Optional[str]
    description: str
    quantity: Decimal
    unit_price_paise: int
    line_total_paise: int


@dataclass
class ExtractedPO:
    po_number: Optional[str] = None
    po_date: Optional[date] = None
    vendor_name: Optional[str] = None
    document_total_paise: Optional[int] = None
    line_items: List[ExtractedLineItem] = field(default_factory=list)
    extraction_method: str = "text_layer"  # "text_layer" | "ocr" | "unreadable"
    warning: Optional[str] = None


def is_text_layer_readable(text: str) -> bool:
    """
    Distinguishes real digital PO text from empty scans or garbled font encodings
    (such as sample_4_garbled.pdf).
    """
    if not text:
        return False
    stripped = re.sub(r"\s+", " ", text).strip()
    if len(stripped) < 40:
        return False

    non_space = [ch for ch in stripped if not ch.isspace()]
    if not non_space:
        return False

    ascii_alnum = sum(1 for ch in non_space if ("a" <= ch.lower() <= "z") or ("0" <= ch <= "9"))
    alnum_ratio = ascii_alnum / len(non_space)
    if alnum_ratio < 0.50:
        return False

    lower = stripped.lower()
    keyword_hits = sum(1 for kw in DOMAIN_KEYWORDS if kw in lower)
    return keyword_hits >= 2


def _extract_po_number(lines: List[str], full_text: str) -> Optional[str]:
    for pat in PO_NUMBER_PATTERNS:
        m = pat.search(full_text)
        if m:
            candidate = m.group(1).strip()
            if candidate.lower() not in ("date", "no", "number"):
                return candidate

    # Boxed header grid fallback (label on line i, value on line i+1)
    for idx, line in enumerate(lines):
        if re.search(r"^(?:Purchase\s*Order\s*No\.?|PO\s*Number|P\.?\s*O\.?\s*#)$", line.strip(), re.IGNORECASE):
            if idx + 1 < len(lines):
                nxt = lines[idx + 1].strip().split()[0]
                if re.match(r"^[A-Z0-9][A-Z0-9\-/]{2,40}$", nxt, re.IGNORECASE):
                    return nxt
    return None


def _extract_po_date(lines: List[str], full_text: str) -> Optional[date]:
    for pat in PO_DATE_PATTERNS:
        m = pat.search(full_text)
        if m:
            parsed = parse_po_date(m.group(1))
            if parsed:
                return parsed

    for idx, line in enumerate(lines):
        if re.search(r"^(?:Order\s*Date|PO\s*Date)$", line.strip(), re.IGNORECASE):
            if idx + 1 < len(lines):
                parsed = parse_po_date(lines[idx + 1].strip())
                if parsed:
                    return parsed
    return None


def _extract_vendor(lines: List[str]) -> Optional[str]:
    for idx, line in enumerate(lines):
        clean = line.strip()
        m = VENDOR_INLINE_RE.match(clean)
        if m:
            val = m.group(1).strip()
            # Strip trailing "Delivery : ..." if both sit on the same horizontal row
            val = re.split(r"\s{2,}|\s+(?:Delivery|Payment|PO\s*Date|Order\s*Date)\s*[:\-]", val, maxsplit=1, flags=re.IGNORECASE)[0]
            if val:
                return val.strip()

        if re.match(r"^(?:SUPPLIER|VENDOR)(?:\s+DELIVER\s+TO)?$", clean, re.IGNORECASE):
            if idx + 1 < len(lines):
                nxt = lines[idx + 1].strip()
                nxt = re.split(r"\s{2,}|\s+PEP\s+Brands", nxt, maxsplit=1, flags=re.IGNORECASE)[0]
                if nxt:
                    return nxt.strip()
    return None


def _extract_document_total(lines: List[str], full_text: str) -> Optional[int]:
    for line in reversed(lines):
        m = TOTAL_LINE_RE.search(line)
        if m:
            paise = parse_money_to_paise(m.group(1))
            if paise is not None:
                return paise
    m = TOTAL_LINE_RE.search(full_text)
    if m:
        return parse_money_to_paise(m.group(1))
    return None


def _parse_tables(raw_tables: List[List[List[Optional[str]]]]) -> List[ExtractedLineItem]:
    items: List[ExtractedLineItem] = []
    for table in raw_tables:
        if not table or len(table) < 2:
            continue

        header_idx = -1
        col_map = {}
        for r_idx, row in enumerate(table):
            cells = [re.sub(r"\s+", " ", (c or "")).strip().lower() for c in row]
            joined = " ".join(cells)
            if ("qty" in joined or "quantity" in joined) and (
                "amount" in joined or "total" in joined or "price" in joined or "rate" in joined
            ):
                header_idx = r_idx
                for c_idx, cell in enumerate(cells):
                    if any(k in cell for k in ("sku", "item code", "code")):
                        col_map["sku"] = c_idx
                    elif any(k in cell for k in ("desc", "item", "product")):
                        if "code" not in cell:
                            col_map["desc"] = c_idx
                    elif "qty" in cell or "quantity" in cell:
                        col_map["qty"] = c_idx
                    elif "unit" in cell or "rate" in cell or "price" in cell:
                        col_map["price"] = c_idx
                    elif "amount" in cell or "total" in cell:
                        col_map["amount"] = c_idx
                break

        if header_idx == -1 or "qty" not in col_map:
            continue

        for row in table[header_idx + 1 :]:
            cleaned_cells = [re.sub(r"\s+", " ", (c or "")).strip() for c in row]
            row_joined = " ".join(cleaned_cells).lower()
            if not any(cleaned_cells):
                continue
            if "po total" in row_joined or "grand total" in row_joined:
                continue

            qty_raw = cleaned_cells[col_map["qty"]] if col_map["qty"] < len(cleaned_cells) else ""
            qty = parse_quantity(qty_raw)
            if qty is None:
                continue

            sku = cleaned_cells[col_map["sku"]] if "sku" in col_map and col_map["sku"] < len(cleaned_cells) else None
            desc = cleaned_cells[col_map["desc"]] if "desc" in col_map and col_map["desc"] < len(cleaned_cells) else ""

            # Handle tables where currency ("INR") occupies an adjacent column next to the number
            price_paise = None
            if "price" in col_map:
                for offset in (0, 1):
                    idx = col_map["price"] + offset
                    if idx < len(cleaned_cells):
                        cand = parse_money_to_paise(cleaned_cells[idx])
                        if cand is not None:
                            price_paise = cand
                            break

            amount_paise = None
            if "amount" in col_map:
                for offset in (0, 1):
                    idx = col_map["amount"] + offset
                    if idx < len(cleaned_cells):
                        cand = parse_money_to_paise(cleaned_cells[idx])
                        if cand is not None:
                            amount_paise = cand
                            break

            if price_paise is not None and amount_paise is not None:
                items.append(
                    ExtractedLineItem(
                        sku=sku or None,
                        description=desc,
                        quantity=qty,
                        unit_price_paise=price_paise,
                        line_total_paise=amount_paise,
                    )
                )
    return items


def _parse_line_items_from_text(lines: List[str]) -> List[ExtractedLineItem]:
    items: List[ExtractedLineItem] = []
    pending_desc: List[str] = []

    for raw_line in lines:
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not line:
            continue
        lower = line.lower()
        if any(skip in lower for skip in ("po total", "grand total", "terms:", "authorised signatory", "amount in words")):
            pending_desc.clear()
            continue

        m = TEXT_LINE_ITEM_RE.match(line)
        if m:
            sku = m.group(1).upper()
            desc = m.group(2).strip()
            if pending_desc:
                desc = " ".join(pending_desc + [desc]).strip()
                pending_desc.clear()
            qty = parse_quantity(m.group(3))
            price_paise = parse_money_to_paise(m.group(4))
            amount_paise = parse_money_to_paise(m.group(5))
            if qty is not None and price_paise is not None and amount_paise is not None:
                items.append(
                    ExtractedLineItem(
                        sku=sku,
                        description=desc,
                        quantity=qty,
                        unit_price_paise=price_paise,
                        line_total_paise=amount_paise,
                    )
                )
        elif items and not re.search(r"\d{2,}", line) and len(line) < 60 and ":" not in line:
            # Handles wrapped second-line descriptions after a matched row
            items[-1].description = f"{items[-1].description} {line}".strip()

    return items


def parse_po_text(
    full_text: str,
    raw_tables: Optional[List[List[List[Optional[str]]]]] = None,
    method: str = "text_layer",
) -> ExtractedPO:
    lines = [ln for ln in full_text.splitlines() if ln.strip()]
    po_number = _extract_po_number(lines, full_text)
    po_date = _extract_po_date(lines, full_text)
    vendor_name = _extract_vendor(lines)
    doc_total = _extract_document_total(lines, full_text)

    items: List[ExtractedLineItem] = []
    if raw_tables:
        items = _parse_tables(raw_tables)
    if not items:
        items = _parse_line_items_from_text(lines)

    return ExtractedPO(
        po_number=po_number,
        po_date=po_date,
        vendor_name=vendor_name,
        document_total_paise=doc_total,
        line_items=items,
        extraction_method=method,
        warning=None,
    )


def _run_ocr_on_pdf(pdf_bytes: bytes) -> str:
    import pypdfium2 as pdfium
    import pytesseract

    doc = pdfium.PdfDocument(pdf_bytes)
    chunks: List[str] = []
    for page_idx in range(min(len(doc), 5)):
        page = doc[page_idx]
        bitmap = page.render(scale=250 / 72)
        pil_image = bitmap.to_pil()
        chunks.append(pytesseract.image_to_string(pil_image))
    doc.close()
    return "\n".join(chunks)


def extract_po_from_pdf(pdf_bytes: bytes) -> ExtractedPO:
    """
    Reads a PDF's digital text layer first. If empty or garbled (such as a scan
    or corrupted font encoding), falls back to OCR if ENABLE_OCR=true, or returns
    a clean 'unreadable' draft so the user can enter fields manually without garbage.
    """
    text_pages: List[str] = []
    all_tables: List[List[List[Optional[str]]]] = []

    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            for page in pdf.pages[:10]:
                page_text = page.extract_text(layout=False) or ""
                text_pages.append(page_text)
                tables = page.extract_tables() or []
                all_tables.extend(tables)
    except Exception as exc:
        logger.warning("pdfplumber failed to open PDF: %s", str(exc))
        return ExtractedPO(
            extraction_method="unreadable",
            warning="This PDF could not be read automatically. Please enter the PO details manually.",
        )

    combined_text = "\n".join(text_pages)
    if is_text_layer_readable(combined_text):
        return parse_po_text(combined_text, raw_tables=all_tables, method="text_layer")

    # Text layer is empty or garbled (e.g., scanned PO or sample_4_garbled.pdf)
    if settings.ENABLE_OCR:
        try:
            ocr_text = _run_ocr_on_pdf(pdf_bytes)
            if is_text_layer_readable(ocr_text):
                return parse_po_text(ocr_text, raw_tables=None, method="ocr")
        except Exception as exc:
            logger.error("OCR extraction failed: %s", str(exc))

    return ExtractedPO(
        extraction_method="unreadable",
        warning=(
            "This PDF appears to be a scanned image or has a garbled text layer and "
            "cannot be read automatically. Please enter the PO details manually."
        ),
    )

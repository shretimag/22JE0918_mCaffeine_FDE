from __future__ import annotations
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Optional

CURRENCY_PREFIX_RE = re.compile(r"(?:₹|rs\.?|inr)\s*", re.IGNORECASE)
MONEY_TOKEN_RE = re.compile(
    r"(?:₹|rs\.?|inr)?\s*([0-9]{1,3}(?:,[0-9]{2,3})*(?:\.[0-9]{1,2})?|[0-9]+(?:\.[0-9]{1,2})?)",
    re.IGNORECASE,
)

DATE_FORMATS = (
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d.%m.%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%Y-%m-%d",
)


def parse_money_to_paise(raw: Optional[str]) -> Optional[int]:
    """
    Normalizes Indian & standard currency formats into integer paise.
    Examples:
      '₹1,24,500.00' -> 12450000
      'Rs. 124500'   -> 12450000
      'INR 1,24,500' -> 12450000
      '124,500'      -> 12450000
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None

    cleaned = CURRENCY_PREFIX_RE.sub("", text).strip()
    cleaned = cleaned.replace(",", "").replace(" ", "")
    if not cleaned:
        return None

    try:
        dec = Decimal(cleaned)
    except InvalidOperation:
        match = MONEY_TOKEN_RE.search(text)
        if not match:
            return None
        try:
            dec = Decimal(match.group(1).replace(",", ""))
        except InvalidOperation:
            return None

    if dec < 0:
        return None
    paise = int((dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return paise


def parse_quantity(raw: Optional[str]) -> Optional[Decimal]:
    """Parses quantities such as '500', '1,200', or '12.500' into Decimal."""
    if raw is None:
        return None
    cleaned = str(raw).strip().replace(",", "")
    if not cleaned:
        return None
    try:
        val = Decimal(cleaned)
    except InvalidOperation:
        return None
    if val <= 0:
        return None
    return val


def parse_po_date(raw: Optional[str]) -> Optional[date]:
    """
    Parses DD-MM-YYYY, DD/MM/YYYY, DD.MM.YYYY, or DD Mon YYYY into ISO date.
    Assumes day-month-year per specification.
    """
    if raw is None:
        return None
    cleaned = re.sub(r"\s+", " ", str(raw).strip())
    if not cleaned:
        return None

    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None

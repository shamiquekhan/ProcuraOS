"""Unit, currency and payment-term normalisation.

Ported in spirit from Quote Comparison Agent's ``normalization_agent.py``. The
lookup tables are good; the surrounding behaviour is rewritten so that:

* a missing delivery time stays ``None`` instead of defaulting to 14 days;
* unit conversion is explicit and only happens when a factor is known;
* normalisation never mutates the source value — it returns a separate field.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from ...core.errors import ValidationFailed

# Canonical unit for each accepted spelling.
UNIT_ALIASES: dict[str, str] = {
    "ea": "pcs", "each": "pcs", "piece": "pcs", "pieces": "pcs",
    "pc": "pcs", "pcs": "pcs", "unit": "pcs", "units": "pcs",
    "pkt": "pack", "pack": "pack", "packs": "pack",
    "box": "box", "boxes": "box", "carton": "box", "cartons": "box",
    "kg": "kg", "kilo": "kg", "kilos": "kg", "kilogram": "kg", "kilograms": "kg",
    "g": "g", "gram": "g", "grams": "g",
    "t": "tonne", "ton": "tonne", "tonne": "tonne", "tonnes": "tonne",
    "m": "m", "meter": "m", "meters": "m", "metre": "m", "metres": "m",
    "ft": "ft", "foot": "ft", "feet": "ft",
    "l": "l", "lt": "l", "liter": "l", "litre": "l", "liters": "l", "litres": "l",
    "ml": "ml", "milliliter": "ml", "millilitre": "ml",
    "set": "set", "sets": "set",
    "roll": "roll", "rolls": "roll",
    "pair": "pair", "pairs": "pair",
    "sheet": "sheet", "sheets": "sheet",
    "hour": "hour", "hours": "hour", "hr": "hour", "hrs": "hour",
    "day": "day", "days": "day",
}

# Explicit conversion factors. Only conversions listed here are performed;
# anything else is reported, never guessed.
UNIT_CONVERSIONS: dict[tuple[str, str], Decimal] = {
    ("kg", "g"): Decimal(1000),
    ("g", "kg"): Decimal("0.001"),
    ("tonne", "kg"): Decimal(1000),
    ("kg", "tonne"): Decimal("0.001"),
    ("l", "ml"): Decimal(1000),
    ("ml", "l"): Decimal("0.001"),
    ("m", "ft"): Decimal("3.28084"),
    ("ft", "m"): Decimal("0.3048"),
}


def normalize_unit(unit: str | None) -> str | None:
    if unit is None:
        return None
    key = unit.strip().lower()
    if not key:
        return None
    return UNIT_ALIASES.get(key, key)


def convert_quantity(
    quantity: Decimal, from_unit: str, to_unit: str
) -> tuple[Decimal, str | None]:
    """Convert if a factor is known. Returns ``(quantity, warning_or_None)``."""
    src = normalize_unit(from_unit)
    dst = normalize_unit(to_unit)
    if src is None or dst is None:
        return quantity, f"cannot convert from {from_unit!r} to {to_unit!r}: unit unknown"
    if src == dst:
        return quantity, None
    factor = UNIT_CONVERSIONS.get((src, dst))
    if factor is None:
        return quantity, (
            f"no conversion factor from {src!r} to {dst!r}; "
            "line left in original unit"
        )
    return quantity * factor, None


@dataclass(frozen=True, slots=True)
class PaymentTerms:
    raw: str
    net_days: int
    discount_percent: Decimal = Decimal("0")
    discount_days: int = 0
    is_cod: bool = False
    is_prepaid: bool = False


_NET_RE = re.compile(r"net\s*(\d+)", re.IGNORECASE)
_DISCOUNT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*/\s*(\d+)\s*net\s*(\d+)", re.IGNORECASE)
_BARE_NUM_RE = re.compile(r"(\d+)")


def parse_payment_terms(text: str | None, *, default_net_days: int = 30) -> PaymentTerms:
    """Parse common payment-term spellings into a structured value.

    ``default_net_days`` is used only when the text is empty *and* is recorded
    in ``raw`` as an assumption, so the caller can show it.
    """
    if not text or not text.strip():
        return PaymentTerms(raw=f"Net {default_net_days} (assumed)", net_days=default_net_days)

    raw = text.strip()
    upper = raw.upper()

    if "COD" in upper or "CASH ON DELIVERY" in upper:
        return PaymentTerms(raw=raw, net_days=0, is_cod=True)
    if "PREPAID" in upper or "PREPAY" in upper or "ADVANCE" in upper:
        return PaymentTerms(raw=raw, net_days=0, is_prepaid=True)

    m = _DISCOUNT_RE.search(raw)
    if m:
        return PaymentTerms(
            raw=raw,
            discount_percent=Decimal(m.group(1)),
            discount_days=int(m.group(2)),
            net_days=int(m.group(3)),
        )

    m = _NET_RE.search(raw)
    if m:
        return PaymentTerms(raw=raw, net_days=int(m.group(1)))

    m = _BARE_NUM_RE.search(raw)
    if m:
        return PaymentTerms(raw=raw, net_days=int(m.group(1)))

    raise ValidationFailed(f"cannot interpret payment terms {raw!r}")


CURRENCY_ALIASES: dict[str, str] = {
    "$": "USD", "US$": "USD", "USD": "USD", "DOLLAR": "USD", "DOLLARS": "USD",
    "€": "EUR", "EUR": "EUR", "EURO": "EUR", "EUROS": "EUR",
    "£": "GBP", "GBP": "GBP", "POUND": "GBP", "POUNDS": "GBP",
    "₹": "INR", "INR": "INR", "RUPEE": "INR", "RUPEES": "INR",
    "AED": "AED", "SGD": "SGD", "AUD": "AUD", "CAD": "CAD", "CHF": "CHF",
    "¥": "JPY", "JPY": "JPY", "YEN": "JPY", "KRW": "KRW", "₩": "KRW",
}


def normalize_currency(text: str | None) -> str | None:
    if not text:
        return None
    key = text.strip().upper()
    return CURRENCY_ALIASES.get(key)


def normalize_item_code(code: str | None) -> str | None:
    if not code:
        return None
    cleaned = "".join(ch for ch in code.upper().strip() if ch.isalnum() or ch in "-_/")
    return cleaned or None


def normalize_description(text: str) -> str:
    return " ".join(text.split()).strip().lower()

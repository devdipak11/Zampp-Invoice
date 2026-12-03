"""Money helpers. Decimal everywhere, ROUND_HALF_UP to 2dp, Indian digit grouping for messages."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

TWO = Decimal("0.01")


def D(value: Any) -> Decimal:
    """Convert anything number-like to a 2dp Decimal. Strings may carry commas or the rupee sign."""
    if value is None or value == "":
        return Decimal("0.00")
    if isinstance(value, Decimal):
        d = value
    elif isinstance(value, float):
        d = Decimal(repr(value))
    elif isinstance(value, int):
        d = Decimal(value)
    else:
        s = str(value).replace(",", "").replace("₹", "").replace("Rs.", "").replace("INR", "").strip()
        if s in ("", "-", "."):
            return Decimal("0.00")
        try:
            d = Decimal(s)
        except InvalidOperation as exc:
            raise ValueError(f"Not an amount: {value!r}") from exc
    return d.quantize(TWO, rounding=ROUND_HALF_UP)


def maybe_D(value: Any) -> Decimal | None:
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return None
    try:
        return D(value)
    except ValueError:
        return None


def q(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def inr(value: Any, decimals: bool = True) -> str:
    """₹1,23,456.00 style formatting (Indian grouping)."""
    d = D(value)
    neg = d < 0
    d = abs(d)
    whole, frac = f"{d:.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    out = f"₹{whole}" + (f".{frac}" if decimals else "")
    return f"-{out}" if neg else out


def to_json(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:.2f}"

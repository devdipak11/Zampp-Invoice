"""GSTIN format and mod-36 checksum validation (the 15th character is a check digit)."""
from __future__ import annotations

import re

CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")

STATE_NAMES = {
    "01": "Jammu & Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
    "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh",
    "10": "Bihar", "19": "West Bengal", "23": "Madhya Pradesh", "24": "Gujarat", "27": "Maharashtra",
    "29": "Karnataka", "32": "Kerala", "33": "Tamil Nadu", "36": "Telangana", "37": "Andhra Pradesh",
}


def checksum_char(first14: str) -> str:
    """Compute the check character for the first 14 characters of a GSTIN."""
    if len(first14) != 14:
        raise ValueError("need exactly 14 characters")
    total = 0
    for i, ch in enumerate(first14.upper()):
        value = CHARSET.index(ch)
        product = value * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    return CHARSET[(36 - total % 36) % 36]


def normalize(gstin: str | None) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", gstin or "").upper()


def is_valid_format(gstin: str | None) -> bool:
    return bool(GSTIN_RE.match(normalize(gstin)))


def is_valid(gstin: str | None) -> bool:
    g = normalize(gstin)
    if not GSTIN_RE.match(g):
        return False
    return checksum_char(g[:14]) == g[14]


def make(state_code: str, pan: str, entity_no: str = "1") -> str:
    """Build a valid GSTIN from state code + PAN (used by the test-data generator)."""
    first14 = f"{state_code}{pan.upper()}{entity_no}Z"
    return first14 + checksum_char(first14)


def state_code(gstin: str | None) -> str | None:
    g = normalize(gstin)
    return g[:2] if len(g) >= 2 and g[:2].isdigit() else None


def explain_invalid(gstin: str | None) -> str:
    g = normalize(gstin)
    if not g:
        return "No GSTIN printed on the invoice."
    if len(g) != 15:
        return f"GSTIN {g} has {len(g)} characters; a GSTIN has 15."
    if not GSTIN_RE.match(g):
        return f"GSTIN {g} does not follow the GSTIN pattern (state code, PAN, entity number, 'Z', check digit)."
    if checksum_char(g[:14]) != g[14]:
        return f"GSTIN {g} fails the check-digit test (expected '{checksum_char(g[:14])}' as the last character) — likely a typo or a misread."
    return f"GSTIN {g} is valid."

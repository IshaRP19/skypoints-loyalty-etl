"""Date parsing / derivation helpers. Parsers return None for anything invalid instead of raising."""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Optional

from .config import NULL_TOKENS, STALE_AFTER_DAYS

KNOWN_FORMATS = {"YYYYMMDD", "MMDDYYYY_NOPAD", "DDMMYYYY_NOPAD", "M/D/YYYY", "YYYY-MM-DD"}
_NOPAD = {"MMDDYYYY_NOPAD": "%m%d%Y", "DDMMYYYY_NOPAD": "%d%m%Y"}


def clean(value) -> Optional[str]:
    """Trim; map '', NULL, N/A ... to None."""
    if value is None:
        return None
    s = str(value).strip()
    return None if s.upper() in NULL_TOKENS else s


def parse_date(raw, fmt: str) -> Optional[date]:
    if fmt not in KNOWN_FORMATS:
        raise ValueError(f"unknown date format: {fmt}")
    s = clean(raw)
    if s is None:
        return None
    try:
        if fmt == "YYYYMMDD":
            return datetime.strptime(s, "%Y%m%d").date() if re.fullmatch(r"\d{8}", s) else None
        if fmt in _NOPAD:
            # an 8-digit date stored as a number loses its leading zero (03051985 -> 3051985)
            return datetime.strptime(s.zfill(8), _NOPAD[fmt]).date() if re.fullmatch(r"\d{7,8}", s) else None
        if fmt == "M/D/YYYY":
            m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
            return date(int(m[3]), int(m[1]), int(m[2])) if m else None
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)  # YYYY-MM-DD
        return date(int(m[1]), int(m[2]), int(m[3])) if m else None
    except ValueError:  # month 13, 31 Feb, ...
        return None


def leading_zero_lost(raw, fmt: str) -> bool:
    s = clean(raw)
    return fmt in _NOPAD and s is not None and re.fullmatch(r"\d{7}", s) is not None


def compute_age(dob: Optional[date], as_of: date) -> Optional[int]:
    """Whole years between dob and as_of; None when unknown or dob is in the future."""
    if dob is None or dob > as_of:
        return None
    return as_of.year - dob.year - ((as_of.month, as_of.day) < (dob.month, dob.day))


def is_stale(last_flight: Optional[date], as_of: date, days: int = STALE_AFTER_DAYS) -> Optional[bool]:
    """True when more than `days` days have passed since the last flight. None when there is no flight date."""
    if last_flight is None:
        return None
    return (as_of - last_flight).days > days

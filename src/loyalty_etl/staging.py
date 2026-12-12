"""RawMember -> StagingMember: typing, normalisation and the derived columns Age and Stale_Member."""
from __future__ import annotations

from datetime import date

from .config import COUNTRY_ALIASES, SOURCE_DATE_FORMATS
from .dates import clean, compute_age, is_stale, parse_date
from .models import RawMember, StagingMember


def member_key(name) -> str:
    """Business key. The brief marks Member Name as the key column; trim + upper-case to be forgiving."""
    return (clean(name) or "").upper()


def resolve_country(code) -> str | None:
    c = clean(code)
    return COUNTRY_ALIASES.get(c.upper()) if c else None


def to_staging(raw: RawMember, as_of: date) -> StagingMember:
    fmts = SOURCE_DATE_FORMATS[raw.source_system]
    enrollment = parse_date(raw.enrollment_date, fmts["enrollment_date"])
    flight = parse_date(raw.last_flight_date, fmts["last_flight_date"])
    dob = parse_date(raw.dob, fmts["dob"])
    tier = clean(raw.tier_code)
    return StagingMember(
        member_key=member_key(raw.member_name),
        member_name=clean(raw.member_name),
        member_id=clean(raw.member_id),
        enrollment_date=enrollment,
        last_flight_date=flight,
        tier_code=tier.upper() if tier else None,
        agent_name=clean(raw.agent_name),
        state=clean(raw.state),
        country_raw=clean(raw.country),
        country_code=resolve_country(raw.country),
        post_code=clean(raw.post_code),
        dob=dob,
        is_active=(clean(raw.is_active) or "").upper() or None,
        customer_type=(clean(raw.customer_type) or "").upper() or None,
        age=compute_age(dob, as_of),
        stale_member=is_stale(flight, as_of),
        source_system=raw.source_system,
        source_file=raw.source_file,
        line_no=raw.line_no,
        batch_date=raw.batch_date,
    )

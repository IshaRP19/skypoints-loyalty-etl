from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional

ERROR, WARN, INFO = "ERROR", "WARN", "INFO"


@dataclass
class Issue:
    rule: str
    severity: str
    message: str
    source_file: str = ""
    line_no: Optional[int] = None
    member: str = ""
    column: str = ""
    value: str = ""

    def as_row(self) -> dict:
        return {"rule": self.rule, "severity": self.severity, "source_file": self.source_file,
                "line_no": self.line_no if self.line_no is not None else "", "member": self.member,
                "column": self.column, "value": self.value, "message": self.message}


@dataclass
class RawMember:
    """One record exactly as received (all strings)."""
    source_system: str  # FLAT | USA | IND | AUS
    source_file: str
    line_no: int
    batch_date: date
    member_name: Optional[str] = None
    member_id: Optional[str] = None
    enrollment_date: Optional[str] = None
    last_flight_date: Optional[str] = None
    tier_code: Optional[str] = None
    agent_name: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    post_code: Optional[str] = None
    dob: Optional[str] = None
    is_active: Optional[str] = None
    customer_type: Optional[str] = None


CSV_FIELDS = [
    "member_key", "member_name", "member_id", "enrollment_date", "last_flight_date", "tier_code",
    "agent_name", "state", "country_code", "post_code", "dob", "is_active", "customer_type",
    "age", "stale_member", "source_system", "source_file", "batch_date",
]


@dataclass
class StagingMember:
    """Typed record + derived columns (Age, Stale_Member) + row-level DQ result."""
    member_key: str
    member_name: Optional[str]
    member_id: Optional[str]
    enrollment_date: Optional[date]
    last_flight_date: Optional[date]
    tier_code: Optional[str]
    agent_name: Optional[str]
    state: Optional[str]
    country_raw: Optional[str]
    country_code: Optional[str]
    post_code: Optional[str]
    dob: Optional[date]
    is_active: Optional[str]
    customer_type: Optional[str]
    age: Optional[int]
    stale_member: Optional[bool]
    source_system: str
    source_file: str
    line_no: int
    batch_date: date
    dq_errors: list = field(default_factory=list)
    dq_warnings: list = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return not self.dq_errors

    def as_csv_row(self) -> dict:
        row = {k: getattr(self, k, "") for k in CSV_FIELDS}
        for k, v in row.items():
            row[k] = "" if v is None else v.isoformat() if isinstance(v, date) else v
        row["stale_member"] = "" if self.stale_member is None else str(self.stale_member).upper()
        return row

    @classmethod
    def from_csv_row(cls, row: dict) -> "StagingMember":
        d = lambda k: date.fromisoformat(row[k]) if row.get(k) else None  # noqa: E731
        s = lambda k: row.get(k) or None  # noqa: E731
        return cls(
            member_key=row["member_key"], member_name=s("member_name"), member_id=s("member_id"),
            enrollment_date=d("enrollment_date"), last_flight_date=d("last_flight_date"),
            tier_code=s("tier_code"), agent_name=s("agent_name"), state=s("state"),
            country_raw=s("country_code"), country_code=s("country_code"), post_code=s("post_code"),
            dob=d("dob"), is_active=s("is_active"), customer_type=s("customer_type"),
            age=int(row["age"]) if row.get("age") else None,
            stale_member={"TRUE": True, "FALSE": False}.get(row.get("stale_member", "")),
            source_system=row["source_system"], source_file=row["source_file"], line_no=0,
            batch_date=d("batch_date"),
        )

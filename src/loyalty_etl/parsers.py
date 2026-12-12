"""Readers for the flat file and the country-specific CSV / XLSX extracts -> RawMember (all strings)."""
from __future__ import annotations

import csv
import re
from datetime import date, datetime
from pathlib import Path

from .config import EXPECTED_FLAT_COLUMNS
from .models import ERROR, WARN, Issue, RawMember

_ALIASES = {  # normalised header -> canonical field
    "id": "member_id", "uniqueid": "member_id",
    "name": "member_name", "membername": "member_name",
    "tiercode": "tier_code", "tiertype": "tier_code",
    "enrollmentdate": "enrollment_date", "dateofenrollment": "enrollment_date",
    "flightdate": "last_flight_date", "dateofflight": "last_flight_date", "lastflightdate": "last_flight_date",
    "dob": "dob", "dateofbirth": "dob",
    "individualorcorporate": "customer_type",
}


def _norm(header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(header).lower())


def parse_flat_file(path, batch_date: date) -> tuple[list[RawMember], list[Issue]]:
    """Pipe-delimited file: H record names the columns, D records carry data.
    Columns are mapped by the header, so a missing Post_Code (as in the sample) does not shift the others."""
    path = Path(path)
    members: list[RawMember] = []
    issues: list[Issue] = []
    columns: list[str] | None = None

    for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        if not line.strip():
            continue
        parts = line.strip().strip("|").split("|")  # lines are wrapped in pipes: |D|a|b|
        rec_type, values = parts[0].strip().upper(), [p.strip() for p in parts[1:]]
        if rec_type == "H":
            columns = [_norm(v) for v in values]
            columns = [{"memberid": "member_id", "membername": "member_name", "enrollmentdate": "enrollment_date",
                        "lastflightdate": "last_flight_date", "tiercode": "tier_code", "agentname": "agent_name",
                        "postcode": "post_code", "isactive": "is_active"}.get(c, c) for c in columns]
            missing = [c for c in EXPECTED_FLAT_COLUMNS if c not in columns]
            extra = [c for c in columns if c not in EXPECTED_FLAT_COLUMNS]
            if missing or extra:
                issues.append(Issue("HEADER_LAYOUT_DRIFT", WARN,
                                    f"header differs from the agreed layout: missing={missing} unexpected={extra}",
                                    path.name, line_no))
            continue
        if rec_type != "D":
            issues.append(Issue("UNKNOWN_RECORD_TYPE", ERROR, f"record type {rec_type!r} is neither H nor D",
                                path.name, line_no))
            continue
        if columns is None:
            columns = [c for c in EXPECTED_FLAT_COLUMNS if c != "post_code"]
            issues.append(Issue("MISSING_HEADER", WARN, "no H record before first D record; assumed default layout",
                                path.name, line_no))
        if len(values) != len(columns):
            issues.append(Issue("FIELD_COUNT_MISMATCH", ERROR,
                                f"expected {len(columns)} fields, got {len(values)}", path.name, line_no,
                                member=values[0] if values else ""))
            continue
        members.append(RawMember(source_system="FLAT", source_file=path.name, line_no=line_no,
                                 batch_date=batch_date, **dict(zip(columns, values))))
    return members, issues


def _from_tabular(rows, header, source_system: str, country: str, path: Path, batch_date: date) -> list[RawMember]:
    mapping = {i: _ALIASES[_norm(h)] for i, h in enumerate(header) if _norm(h) in _ALIASES}
    out = []
    for line_no, row in rows:
        data = {field: _cell(row[i]) for i, field in mapping.items() if i < len(row)}
        if not any(v for v in data.values()):
            continue  # blank spreadsheet row
        out.append(RawMember(source_system=source_system, source_file=path.name, line_no=line_no,
                             batch_date=batch_date, country=country, **data))
    return out


def _cell(value):
    if value is None:
        return None
    if isinstance(value, (datetime, date)):  # real Excel dates -> ISO text
        return value.date().isoformat() if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def parse_csv_extract(path, source_system: str, country: str, batch_date: date) -> tuple[list[RawMember], list[Issue]]:
    path = Path(path)
    with path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        rows = [(n, r) for n, r in enumerate(reader, start=2)]
    return _from_tabular(rows, header, source_system, country, path, batch_date), []


def parse_xlsx_extract(path, source_system: str, country: str, batch_date: date) -> tuple[list[RawMember], list[Issue]]:
    from openpyxl import load_workbook

    path = Path(path)
    ws = load_workbook(path, read_only=True, data_only=True).active
    all_rows = list(ws.iter_rows(values_only=True))
    header, body = all_rows[0], all_rows[1:]
    return _from_tabular(list(enumerate(body, start=2)), header, source_system, country, path, batch_date), []

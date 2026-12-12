"""Semi-structured JSON redemption feed -> flat, queryable rows; join back to member profiles."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Optional

from .config import REDEMPTION_STATUSES
from .dates import clean, parse_date
from .models import ERROR, WARN, Issue

FLAT_COLUMNS = ["txn_id", "member_id", "feed_date", "txn_date", "partner", "miles_redeemed", "status", "source_file"]


@dataclass
class Redemption:
    txn_id: Optional[str]
    member_id: Optional[str]
    feed_date: Optional[date]
    txn_date: Optional[date]
    partner: Optional[str]
    miles_redeemed: Optional[int]
    status: Optional[str]
    source_file: str
    position: int = 0  # order of appearance, tie-breaker for dedup

    def as_row(self) -> dict:
        return {c: ("" if getattr(self, c) is None else getattr(self, c)) for c in FLAT_COLUMNS}


def load_feed_documents(path) -> list[dict]:
    """File may hold one JSON object, a JSON array of objects, or NDJSON (one object per line)."""
    text = Path(path).read_text(encoding="utf-8-sig")
    try:
        doc = json.loads(text)
        return doc if isinstance(doc, list) else [doc]
    except json.JSONDecodeError:
        return [json.loads(line) for line in text.splitlines() if line.strip()]


def _miles(value) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def flatten_feed(docs: list[dict], source_file: str) -> tuple[list[Redemption], list[Issue]]:
    """One output row per redemption. Rows that cannot be used are reported as ERROR issues and dropped;
    soft problems (unknown status) are WARN and the row is kept."""
    rows: list[Redemption] = []
    issues: list[Issue] = []
    pos = 0
    for doc_no, doc in enumerate(docs, start=1):
        member_id = clean(doc.get("member_id")) if isinstance(doc, dict) else None
        feed_date = parse_date(doc.get("feed_date"), "YYYYMMDD") if isinstance(doc, dict) else None
        if member_id is None:
            issues.append(Issue("REDEMPTION_MISSING_MEMBER_ID", ERROR, "document has no member_id", source_file, doc_no))
            continue
        if feed_date is None:
            issues.append(Issue("REDEMPTION_BAD_FEED_DATE", WARN, f"feed_date {doc.get('feed_date')!r} is not YYYYMMDD",
                                source_file, doc_no, member_id, "feed_date", str(doc.get("feed_date"))))
        txns = doc.get("redemptions")
        if not isinstance(txns, list) or not txns:
            issues.append(Issue("REDEMPTION_EMPTY", WARN, "no redemptions in document", source_file, doc_no, member_id))
            continue
        for txn in txns:
            pos += 1
            txn_id = clean(txn.get("txn_id"))
            txn_date = parse_date(txn.get("txn_date"), "YYYYMMDD")
            miles = _miles(txn.get("miles_redeemed"))
            status = (clean(txn.get("status")) or "").upper() or None
            problems = []
            if txn_id is None:
                problems.append(("REDEMPTION_MISSING_TXN_ID", "txn_id", txn.get("txn_id")))
            if txn_date is None:
                problems.append(("REDEMPTION_BAD_TXN_DATE", "txn_date", txn.get("txn_date")))
            if miles is None or miles < 0:
                problems.append(("REDEMPTION_BAD_MILES", "miles_redeemed", txn.get("miles_redeemed")))
            if problems:
                for rule, col, val in problems:
                    issues.append(Issue(rule, ERROR, f"{col}={val!r} is invalid; transaction rejected", source_file,
                                        doc_no, member_id, col, str(val)))
                continue
            if feed_date and txn_date > feed_date:
                issues.append(Issue("REDEMPTION_TXN_AFTER_FEED", WARN, "txn_date is after feed_date", source_file,
                                    doc_no, member_id, "txn_date", str(txn_date)))
            if status not in REDEMPTION_STATUSES:
                issues.append(Issue("REDEMPTION_UNKNOWN_STATUS", WARN, f"status {status!r} not in {sorted(REDEMPTION_STATUSES)}",
                                    source_file, doc_no, member_id, "status", str(status)))
            rows.append(Redemption(txn_id, member_id, feed_date, txn_date, clean(txn.get("partner")), miles, status,
                                   source_file, pos))
    return rows, issues


def dedupe_latest(rows: list[Redemption]) -> tuple[list[Redemption], list[Issue]]:
    """txn_id is the key. The same transaction re-sent in a later feed (e.g. PENDING -> COMPLETED) replaces the earlier copy."""
    best: dict[str, Redemption] = {}
    issues: list[Issue] = []
    for r in rows:
        cur = best.get(r.txn_id)
        if cur is not None:
            issues.append(Issue("REDEMPTION_DUPLICATE_TXN", WARN, f"txn_id {r.txn_id} received more than once; latest kept",
                                r.source_file, member=r.member_id or "", column="txn_id", value=r.txn_id))
        if cur is None or (r.feed_date or date.min, r.position) >= (cur.feed_date or date.min, cur.position):
            best[r.txn_id] = r
    return list(best.values()), issues


def join_to_members(redemptions: list[Redemption], members: list) -> tuple[list[dict], list[Issue]]:
    """Left join redemptions -> member profile on member_id. Every member is in exactly one country table,
    so the join cannot fan out. Orphans (no profile) are kept with member_found = FALSE and reported."""
    by_id: dict[str, object] = {}
    dup_ids: set[str] = set()
    for m in members:
        if m.member_id in by_id:
            dup_ids.add(m.member_id)
        by_id[m.member_id] = m
    out, issues = [], []
    for r in redemptions:
        m = by_id.get(r.member_id)
        row = r.as_row()
        row.update({"member_found": m is not None,
                    "member_name": m.member_name if m else "", "country_code": m.country_code if m else "",
                    "tier_code": (m.tier_code or "") if m else "", "stale_member": "" if not m or m.stale_member is None else m.stale_member})
        out.append(row)
        if m is None:
            issues.append(Issue("REDEMPTION_ORPHAN_MEMBER", WARN, f"member_id {r.member_id} not found in any country table",
                                r.source_file, member=r.member_id or "", column="member_id", value=r.member_id or ""))
        elif r.member_id in dup_ids:
            issues.append(Issue("REDEMPTION_AMBIGUOUS_MEMBER", ERROR, f"member_id {r.member_id} maps to several members; join is not 1:1",
                                r.source_file, member=r.member_id or "", column="member_id", value=r.member_id or ""))
    return out, issues

"""Split members into per-country tables; 'latest record wins' when a member has moved countries."""
from __future__ import annotations

from datetime import date
from typing import Iterable

from .config import TARGET_TABLES
from .models import StagingMember


def recency_key(m: StagingMember) -> tuple:
    """Ordering used to pick the winner. Mirrors the ORDER BY in sql/06_transform_targets.sql:
    last flight date (NULL loses), then the batch that delivered the record, then enrollment date,
    then position in the file (a later row of the same file overrides an earlier one)."""
    return (m.last_flight_date or date.min, m.batch_date, m.enrollment_date or date.min, m.line_no)


def latest_record_wins(records: Iterable[StagingMember]) -> list[StagingMember]:
    """One record per member_key: the most recent one. `records` may mix new rows and rows already in the targets."""
    winners: dict[str, StagingMember] = {}
    for rec in records:
        cur = winners.get(rec.member_key)
        if cur is None or recency_key(rec) >= recency_key(cur):
            winners[rec.member_key] = rec
    return list(winners.values())


def split_by_country(winners: Iterable[StagingMember]) -> dict[str, list[StagingMember]]:
    """Group winners by target table. Every known table is present in the result, even when empty."""
    tables: dict[str, list[StagingMember]] = {t: [] for t in TARGET_TABLES.values()}
    for m in winners:
        tables[TARGET_TABLES[m.country_code]].append(m)  # country_code is validated upstream
    return tables


def route_members(new_valid: list[StagingMember], existing: list[StagingMember] | None = None
                  ) -> tuple[dict[str, list[StagingMember]], list[StagingMember]]:
    """Returns (tables, moved).
    Candidates = new valid rows + what the target tables already hold, so a late-arriving *older* record
    cannot overwrite a newer one, and a member whose newest record is in another country leaves the old table.
    `moved` lists winners whose country changed compared with the existing state."""
    existing = existing or []
    prev_country = {m.member_key: m.country_code for m in existing}
    winners = latest_record_wins([*existing, *new_valid])
    moved = [w for w in winners if w.member_key in prev_country and prev_country[w.member_key] != w.country_code]
    return split_by_country(winners), moved

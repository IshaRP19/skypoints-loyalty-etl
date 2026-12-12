"""End-to-end run: parse -> stage -> validate -> route to country tables; redemptions -> flatten -> join."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .config import TARGET_TABLES
from .models import CSV_FIELDS, ERROR, WARN, Issue, RawMember, StagingMember
from .parsers import parse_csv_extract, parse_flat_file, parse_xlsx_extract
from .redemptions import (FLAT_COLUMNS, Redemption, dedupe_latest, flatten_feed, join_to_members,
                          load_feed_documents)
from .staging import to_staging
from .transform import route_members
from .validation import reconcile_source_to_staging, validate_batch, validate_row

# kind -> (reader, source_system, country)
SOURCE_KINDS = {
    "flat": (parse_flat_file, "FLAT", None),
    "usa": (parse_csv_extract, "USA", "USA"),
    "ind": (parse_csv_extract, "IND", "IND"),
    "aus": (parse_xlsx_extract, "AUS", "AUS"),
}


@dataclass
class PipelineResult:
    staged: list[StagingMember] = field(default_factory=list)
    rejected: list[StagingMember] = field(default_factory=list)
    tables: dict[str, list[StagingMember]] = field(default_factory=dict)
    moved: list[StagingMember] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    redemptions: list[Redemption] = field(default_factory=list)
    redemptions_enriched: list[dict] = field(default_factory=list)


def stage_sources(sources: list[tuple[str, Path]], as_of: date, batch_date: date | None = None
                  ) -> tuple[list[RawMember], list[StagingMember], list[Issue]]:
    batch_date = batch_date or as_of
    raws: list[RawMember] = []
    issues: list[Issue] = []
    for kind, path in sources:
        reader, system, country = SOURCE_KINDS[kind]
        got, iss = reader(path, batch_date) if kind == "flat" else reader(path, system, country, batch_date)
        raws += got
        issues += iss
    staged = [to_staging(r, as_of) for r in raws]
    for r, s in zip(raws, staged):
        row_issues = validate_row(r, s, as_of)
        issues += row_issues
        s.dq_errors = [i.rule for i in row_issues if i.severity == ERROR]
        s.dq_warnings = [i.rule for i in row_issues if i.severity == WARN]
    issues += validate_batch(raws, staged)
    issues += reconcile_source_to_staging(raws, staged)
    return raws, staged, issues


def run_pipeline(sources: list[tuple[str, Path]], redemption_files: list[Path], as_of: date,
                 previous: list[StagingMember] | None = None) -> PipelineResult:
    res = PipelineResult()
    _, res.staged, res.issues = stage_sources(sources, as_of)
    res.rejected = [s for s in res.staged if not s.is_valid]
    valid = [s for s in res.staged if s.is_valid]
    res.tables, res.moved = route_members(valid, previous)

    flat: list[Redemption] = []
    for path in redemption_files:
        rows, iss = flatten_feed(load_feed_documents(path), Path(path).name)
        flat += rows
        res.issues += iss
    res.redemptions, iss = dedupe_latest(flat)
    res.issues += iss
    members = [m for rows in res.tables.values() for m in rows]
    res.redemptions_enriched, iss = join_to_members(res.redemptions, members)
    res.issues += iss
    return res


def _write(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def write_outputs(res: PipelineResult, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    stg_fields = CSV_FIELDS + ["dq_errors", "dq_warnings"]
    _write(out / "staging.csv", stg_fields,
           [{**s.as_csv_row(), "dq_errors": ";".join(s.dq_errors), "dq_warnings": ";".join(s.dq_warnings)} for s in res.staged])
    for table in TARGET_TABLES.values():
        _write(out / f"{table.lower()}.csv", CSV_FIELDS, [m.as_csv_row() for m in res.tables.get(table, [])])
    _write(out / "rejects.csv", stg_fields,
           [{**s.as_csv_row(), "dq_errors": ";".join(s.dq_errors), "dq_warnings": ";".join(s.dq_warnings)} for s in res.rejected])
    _write(out / "dq_issues.csv", ["rule", "severity", "source_file", "line_no", "member", "column", "value", "message"],
           [i.as_row() for i in res.issues])
    _write(out / "redemptions_flat.csv", FLAT_COLUMNS, [r.as_row() for r in res.redemptions])
    enriched_fields = FLAT_COLUMNS + ["member_found", "member_name", "country_code", "tier_code", "stale_member"]
    _write(out / "redemptions_enriched.csv", enriched_fields, res.redemptions_enriched)


def load_previous(out: Path) -> list[StagingMember]:
    rows: list[StagingMember] = []
    for table in TARGET_TABLES.values():
        p = out / f"{table.lower()}.csv"
        if p.exists():
            with p.open(newline="", encoding="utf-8") as fh:
                rows += [StagingMember.from_csv_row(r) for r in csv.DictReader(fh)]
    return rows


def summary(res: PipelineResult) -> str:
    sev = {s: sum(1 for i in res.issues if i.severity == s) for s in ("ERROR", "WARN", "INFO")}
    lines = [f"staged rows        : {len(res.staged)}",
             f"rejected rows      : {len(res.rejected)}",
             *[f"  {t:<18}: {len(rows)}" for t, rows in res.tables.items()],
             f"members moved      : {[(m.member_name, m.country_code) for m in res.moved]}",
             f"redemptions loaded : {len(res.redemptions)}",
             f"dq issues          : {sev}"]
    return "\n".join(lines)

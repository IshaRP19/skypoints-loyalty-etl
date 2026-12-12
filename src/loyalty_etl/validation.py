"""Data-quality rules. Each rule returns Issues; ERROR rows are rejected, WARN rows load but are reported.

Row rules   : mandatory fields, lengths, date validity and logic, domains, country resolution.
Batch rules : key uniqueness, member-id reuse, members seen in several countries, placeholder DOBs,
              source-to-staging reconciliation.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date

from .config import (ACTIVE_FLAGS, AGE_MAX_PLAUSIBLE, ISO3_ALIASES, MAX_LEN, SOURCE_DATE_FORMATS, TIER_CODES)
from .dates import clean, leading_zero_lost
from .models import ERROR, INFO, WARN, Issue, RawMember, StagingMember

_DATE_COLS = ("enrollment_date", "last_flight_date", "dob")


def validate_row(raw: RawMember, stg: StagingMember, as_of: date) -> list[Issue]:
    issues: list[Issue] = []
    who = stg.member_name or stg.member_id or f"line {raw.line_no}"

    def add(rule, sev, msg, col="", val=""):
        issues.append(Issue(rule, sev, msg, raw.source_file, raw.line_no, who, col, str(val) if val is not None else ""))

    # mandatory fields (Mandatory = Y in the brief)
    for col in ("member_name", "member_id", "enrollment_date"):
        if clean(getattr(raw, col)) is None:
            add("MANDATORY_MISSING", ERROR, f"{col} is mandatory", col, getattr(raw, col))

    # dates: present but unparseable (month 13, 31 Feb, wrong format, text)
    fmts = SOURCE_DATE_FORMATS[raw.source_system]
    for col in _DATE_COLS:
        rawval, parsed = getattr(raw, col), getattr(stg, col)
        if clean(rawval) is not None and parsed is None:
            add("DATE_INVALID", ERROR if col == "enrollment_date" else WARN,
                f"{col} {rawval!r} is not a valid {fmts[col]} date" + ("" if col == "enrollment_date" else "; loaded as NULL"),
                col, rawval)
        if leading_zero_lost(rawval, fmts[col]):
            add("DATE_LEADING_ZERO_LOST", WARN, f"{col} {rawval!r} has 7 digits: the leading zero was dropped upstream "
                "(date stored as a number); padded to 8", col, rawval)

    # date logic
    if stg.enrollment_date and stg.enrollment_date > as_of:
        add("ENROLLMENT_IN_FUTURE", ERROR, "enrollment date is after the load date", "enrollment_date", stg.enrollment_date)
    if stg.last_flight_date and stg.last_flight_date > as_of:
        add("FLIGHT_IN_FUTURE", WARN, "last flight date is after the load date", "last_flight_date", stg.last_flight_date)
    if stg.enrollment_date and stg.last_flight_date and stg.last_flight_date < stg.enrollment_date:
        add("FLIGHT_BEFORE_ENROLLMENT", WARN, "last flight is before enrollment", "last_flight_date", stg.last_flight_date)
    if stg.dob:
        if stg.dob > as_of:
            add("DOB_IN_FUTURE", WARN, "date of birth is in the future; age not derived", "dob", stg.dob)
        elif stg.age is not None and stg.age > AGE_MAX_PLAUSIBLE:
            add("AGE_IMPLAUSIBLE", WARN, f"derived age {stg.age} > {AGE_MAX_PLAUSIBLE}", "dob", stg.dob)
        if stg.enrollment_date and stg.dob > stg.enrollment_date:
            add("ENROLLED_BEFORE_BIRTH", WARN, "enrollment precedes date of birth", "dob", stg.dob)

    # lengths (brief: name 255, id 18, tier 5, agent 255, state 5, country 5, post code 5, active 1)
    for col, limit in MAX_LEN.items():
        v = clean(getattr(raw, col))
        if v is not None and len(v) > limit:
            add("LENGTH_EXCEEDED", ERROR, f"{col} is {len(v)} chars, max {limit}", col, v)

    # whitespace
    for col in ("member_name", "member_id", "tier_code", "country"):
        v = getattr(raw, col)
        if v is not None and v != v.strip():
            add("WHITESPACE", WARN, f"{col} has leading/trailing spaces; trimmed", col, repr(v))

    # formats and domains
    if stg.member_id and not stg.member_id.isdigit():
        add("MEMBER_ID_FORMAT", WARN, "member_id is not numeric", "member_id", stg.member_id)
    if stg.tier_code and stg.tier_code not in TIER_CODES:
        add("TIER_UNKNOWN", WARN, f"tier {stg.tier_code!r} not in {sorted(TIER_CODES)}", "tier_code", stg.tier_code)
    if stg.is_active and stg.is_active not in ACTIVE_FLAGS:
        add("ACTIVE_FLAG_UNKNOWN", WARN, f"is_active {stg.is_active!r} not in {sorted(ACTIVE_FLAGS)}", "is_active", stg.is_active)

    # country: needed to route the row to a table
    if stg.country_code is None:
        add("COUNTRY_UNKNOWN", ERROR, f"country {raw.country!r} cannot be mapped to a target table", "country", raw.country)
    elif clean(raw.country) and clean(raw.country).upper() not in ISO3_ALIASES:
        add("COUNTRY_NONSTANDARD", WARN, f"country {raw.country!r} normalised to {stg.country_code}", "country", raw.country)
    return issues


def validate_batch(raws: list[RawMember], staged: list[StagingMember]) -> list[Issue]:
    """Rules that look across rows. `staged` is parallel to `raws`."""
    issues: list[Issue] = []

    # key uniqueness inside one file: the same member twice. Latest-wins resolves it, but it is a source defect.
    by_file_key: dict[tuple, list[StagingMember]] = defaultdict(list)
    by_file_id: dict[tuple, list[StagingMember]] = defaultdict(list)
    for s in staged:
        if s.member_key:
            by_file_key[(s.source_file, s.member_key)].append(s)
        if s.member_id:
            by_file_id[(s.source_file, s.member_id)].append(s)
    for (fname, key), rows in by_file_key.items():
        if len(rows) > 1:
            issues.append(Issue("KEY_DUPLICATE", ERROR, f"member {key!r} appears {len(rows)}x in the file (lines "
                                f"{[r.line_no for r in rows]}); latest record kept", fname, rows[-1].line_no, key, "member_name", key))
    for (fname, mid), rows in by_file_id.items():
        if len({r.member_key for r in rows}) > 1:
            issues.append(Issue("MEMBER_ID_DUPLICATE", ERROR, f"member_id {mid} is used by different members "
                                f"{sorted({r.member_name for r in rows})}", fname, rows[-1].line_no, mid, "member_id", mid))

    # same member_id, different member, across source systems -> ids are not globally unique
    ids: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    for s in staged:
        if s.member_id:
            ids[s.member_id][s.member_key].add(s.source_system)
    for mid, owners in ids.items():
        if len(owners) > 1:
            issues.append(Issue("MEMBER_ID_REUSED_ACROSS_SOURCES", WARN,
                                f"member_id {mid} belongs to {len(owners)} different members ({sorted(owners)}) across sources; "
                                "do not join on member_id alone", "", None, mid, "member_id", mid))

    # same member in several countries -> a move; informational, latest record wins
    countries: dict[str, set] = defaultdict(set)
    for s in staged:
        if s.member_key and s.country_code:
            countries[s.member_key].add(s.country_code)
    for key, cs in countries.items():
        if len(cs) > 1:
            issues.append(Issue("MEMBER_IN_MULTIPLE_COUNTRIES", INFO, f"member {key!r} has records in {sorted(cs)}; "
                                "latest record wins", "", None, key, "country", ",".join(sorted(cs))))

    # placeholder DOB: one value dominating a file is not real data (sample: all five rows are 03051985)
    for fname in {s.source_file for s in staged}:
        dobs = [r.dob for r, s in zip(raws, staged) if s.source_file == fname and clean(r.dob)]
        if len(dobs) >= 3:
            value, n = Counter(dobs).most_common(1)[0]
            if n / len(dobs) >= 0.8:
                issues.append(Issue("DOB_PLACEHOLDER_SUSPECTED", WARN, f"{n}/{len(dobs)} rows share DOB {value!r}; "
                                    "looks like a default/test value", fname, None, "", "dob", value))
    return issues


def reconcile_source_to_staging(raws: list[RawMember], staged: list[StagingMember]) -> list[Issue]:
    """Per column: values present in the source must still be present in staging. Catches silent drops such as the
    sample staging table where Agent_Name is populated in the file for all 5 rows but NULL in staging for 4 of them."""
    issues: list[Issue] = []
    if len(raws) != len(staged):
        issues.append(Issue("RECONCILE_ROW_COUNT", ERROR, f"source rows {len(raws)} != staging rows {len(staged)}"))
        return issues
    for col in ("member_name", "member_id", "tier_code", "agent_name", "state", "country", "post_code", "is_active"):
        stg_col = {"country": "country_raw"}.get(col, col)
        src = sum(1 for r in raws if clean(getattr(r, col)) is not None)
        dst = sum(1 for s in staged if getattr(s, stg_col) is not None)
        if dst < src:
            issues.append(Issue("RECONCILE_COLUMN_LOSS", ERROR, f"{col}: {src} non-null in source but {dst} in staging"))
    return issues

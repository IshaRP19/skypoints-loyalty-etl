# Design notes

## Flow

```mermaid
flowchart LR
  A[Flat file<br/>pipe-delimited] --> L[RAW.MEMBER_LANDING<br/>all VARCHAR + lineage]
  B[USA / IND / AUS extracts] --> L
  J[JSON redemption feed] --> R[RAW.REDEMPTION_FEED_RAW<br/>VARIANT]
  L --> S[STG.MEMBER_STG<br/>typed, Age, Stale_Member,<br/>dq_errors / dq_warnings]
  S -- errors --> Q[DQ.MEMBER_REJECT]
  S -- valid --> W{latest record wins<br/>new rows + existing rows}
  W --> T1[TABLE_USA]
  W --> T2[TABLE_INDIA]
  W --> T3[TABLE_AUSTRALIA / CANADA / PHILIPPINES]
  R -- LATERAL FLATTEN --> X[CORE.REDEMPTION<br/>one row per txn_id]
  X --> V[V_REDEMPTION_MEMBER<br/>LEFT JOIN member_id]
  T1 & T2 & T3 --> V
```

| Layer | Purpose | Rule |
|---|---|---|
| RAW | exact copy of what arrived | everything `VARCHAR`; a bad value can never fail the load; keeps file name, row number, batch |
| STG | typed, normalised, derived columns, row-level DQ | bad rows are *flagged*, not dropped |
| DQ | rejects + issue log | rejected rows keep the raw record so they can be fixed and replayed |
| CORE | country tables, redemptions, views | only valid rows; one row per member |

## Deliverable 2: derived columns

* `Age` = whole years between DOB and the load date (`as_of`): `DATEDIFF(year) - (MMDD(as_of) < MMDD(dob))`. NULL when DOB is unknown or in the future.
* `Stale_Member` = `DATEDIFF(day, last_flight_date, as_of) > 90`. Exactly 90 days is **not** stale. NULL when there is no flight date (unknown, not "stale").
* Both are stored as of the load date. Use `CORE.V_MEMBER_ALL_CURRENT` for values as of today without rewriting the tables.

## Deliverable 3: latest record wins

Winner per member (`member_key = UPPER(TRIM(member_name))`), ordered by
`last_flight_date DESC NULLS LAST, batch_date DESC, enrollment_date DESC, row position DESC`.

The candidate set is **the batch plus the rows already in the target tables for the same members**, which gives three properties:

1. a member who moved is removed from the old country's table (`DELETE ... WHERE country <> winner`), in the same transaction as the `MERGE`;
2. a late/re-delivered *older* record never overwrites a newer one;
3. re-running a batch is idempotent (`row_hash` lets `MERGE` skip unchanged rows).

The sample data contains exactly this case: **Mike** is in `USA.csv` (flight 2021-12-30, GLD) and `AUS.xlsx` (flight 2022-08-01, PLT) and ends up only in `TABLE_AUSTRALIA`.

## Deliverable 4: JSON feed and the join back to members

`RAW.REDEMPTION_FEED_RAW.payload` (VARIANT) -> `LATERAL FLATTEN(payload:redemptions)` -> `CORE.REDEMPTION`
(`txn_id`, `member_id`, `feed_date`, `txn_date`, `partner`, `miles_redeemed`, `status`).

* **Idempotency:** `txn_id` is the key. A transaction re-sent later (`PENDING` -> `COMPLETED`) updates the row; an older feed cannot overwrite a newer one.
* **Join:** `CORE.REDEMPTION r LEFT JOIN CORE.V_MEMBER_ALL m ON m.member_id = r.member_id` (view `CORE.V_REDEMPTION_MEMBER`).
  Because every member is in exactly one country table, the join is 1:1 and cannot fan out. A `LEFT JOIN` keeps orphan redemptions visible
  (`member_found = FALSE`) so they can be investigated instead of vanishing.
* **Precondition:** `member_id` must be unique across all country tables (validation F2). The sample country extracts violate this (ids 1, 2, 3 are reused in USA, IND and AUS), so for those sources a source-qualified id is needed before they can be joined to redemptions.
* **At billions of rows:** join through a narrow `MEMBER_DIRECTORY(member_id, member_key, country_code)` maintained by the same `MERGE`, instead of a `UNION ALL` over every country table; cluster `CORE.REDEMPTION` on `txn_date`.

## Deliverable 5: validations

| Rule | Severity | Where |
|---|---|---|
| Mandatory: Member Name, Member ID, Enrollment Date | ERROR (row rejected) | `MANDATORY_MISSING` |
| Key uniqueness: Member Name (the brief's key column) within a file | ERROR (reported, latest kept) | `KEY_DUPLICATE` |
| Member ID used by two different members in a file / across sources | ERROR / WARN | `MEMBER_ID_DUPLICATE`, `MEMBER_ID_REUSED_ACROSS_SOURCES` |
| Enrollment date unparseable or in the future | ERROR | `DATE_INVALID`, `ENROLLMENT_IN_FUTURE` |
| Flight date / DOB unparseable | WARN (loaded as NULL) | `DATE_INVALID` |
| Leading zero lost in numeric dates | WARN (padded) | `DATE_LEADING_ZERO_LOST` |
| Flight before enrollment, DOB in future, age > 120, enrolled before birth | WARN | `FLIGHT_BEFORE_ENROLLMENT`, ... |
| Field length vs. spec (255 / 18 / 5 / 1) | ERROR | `LENGTH_EXCEEDED` |
| Country not mappable to a table | ERROR | `COUNTRY_UNKNOWN` |
| Country spelled `PHIL`, `AU` (not ISO-3) | WARN (normalised) | `COUNTRY_NONSTANDARD` |
| Tier / Is_Active outside the known domain | WARN | `TIER_UNKNOWN`, `ACTIVE_FLAG_UNKNOWN` |
| Header differs from the agreed layout (Post_Code missing) | WARN | `HEADER_LAYOUT_DRIFT` |
| One DOB value on >= 80% of a file | WARN | `DOB_PLACEHOLDER_SUSPECTED` |
| Source vs staging row count / per-column non-null counts | ERROR | `RECONCILE_*` |
| A member in more than one target table; wrong table | ERROR | `TARGET_*` (post-load) |
| Redemptions: missing ids, bad dates, negative/non-numeric miles, duplicates, orphans, unknown status | ERROR / WARN | `REDEMPTION_*` |

### Issues visible in the brief's sample data

| Observation | Why it matters | Handled by |
|---|---|---|
| All 5 DOBs are `03051985` | placeholder / default value; ages meaningless | `DOB_PLACEHOLDER_SUSPECTED` |
| Staging DOB is `3051985` (7 digits) | leading zero lost when the date went through a number | `DATE_LEADING_ZERO_LOST` + zero-padding parser |
| Staging `Agent_Name` is empty for 4 of 5 rows, but the file has `Sam` on every row | silent column loss in the ETL | `RECONCILE_COLUMN_LOSS` |
| Countries `PHIL` and `AU` next to `USA`, `IND`, `CAN` | inconsistent codes; unmapped codes would not reach any table | alias table + `COUNTRY_NONSTANDARD` / `COUNTRY_UNKNOWN` |
| Member IDs `22345` and `2256` next to six-digit ids (`223457`...) | ids of inconsistent length; `22345` is one digit away from `223457`, so a dropped digit would be invisible | numeric/length checks; a min-length or checksum rule needs a decision from the source owner |
| Staging column named `County` | typo for `Country`; naming drift | column mapping by header name |
| Header has no `Post_Code`, but the layout lists it (and as INT) | positional mapping would shift every later column; INT drops leading zeros | header-driven mapping, `HEADER_LAYOUT_DRIFT`, `post_code` stored as VARCHAR |
| Mike in USA and AUS extracts | member moved | latest record wins |
| `AUS.xlsx`: `2021-13-13`, the text `NULL`, mixed real dates and text | invalid date, null token, mixed types | `DATE_INVALID`, null-token cleaning |
| `USA.csv`: dates like `6152022` | MMDDYYYY stored as a number | `MMDDYYYY_NOPAD` |
| `IND.csv`: `8/13/1982` and a spare `Individual or Corporate` column | locale-dependent format; extra attribute | `M/D/YYYY` parser, `customer_type` column |
| IDs 1, 2, 3 in all three extracts | ids are not globally unique | `MEMBER_ID_REUSED_ACROSS_SOURCES` |

## Designed for billions of rows a day

* **Ingest:** external stage + Snowpipe (auto-ingest) for the flat files and JSON; `COPY` load history makes file loads idempotent. Many mid-size files (100-250 MB compressed) load in parallel; do not ship one giant file.
* **No row-by-row work:** typing, derivation and DQ are single set-based `INSERT ... SELECT`s. The Python reference implementation is for tests and demos, not for the volume.
* **Incremental:** only the batch is processed. The "existing state" side of the latest-wins comparison is restricted to the members present in the batch (`member_key IN (...)`), so the targets are never fully scanned.
* **Targets:** clustered on `member_key` so the `MERGE` prunes micro-partitions; `row_hash` avoids rewriting unchanged rows. Redemptions are clustered on `txn_date`.
* **Scale-out of the split:** per-country `MERGE`s are independent, so they can run as parallel tasks on separate warehouses.
* **Operational:** a Snowflake Task graph (or Airflow) runs `04 -> 05 -> 08(A-E) -> 06 -> 08(F-G)` and fails the run if `DQ.DQ_ISSUE` has an `ERROR` count above threshold; rejects are replayable; alert on volume anomalies (rows today vs. 7-day average).

## Assumptions and open questions

1. **Identity.** The brief marks *Member Name* as the key column, so `member_key = UPPER(TRIM(member_name))` is used for de-duplication and "latest wins". Names are not unique in the real world; once a globally unique member id exists, switch the key (one expression in `STG.MEMBER_STG`/`transform.py`).
2. **Flat-file DOB** `03051985` is read as `DDMMYYYY` (3 May 1985). The brief does not say; this is a one-line change in `SOURCE_DATE_FORMATS` / `STG.SOURCE_DATE_FORMAT`.
3. **USA extract dates** are `MMDDYYYY` stored as numbers, so the day is always two digits and `1052022` is 5 Jan 2022 (not 10 May).
4. **IND extract dates** are `M/D/YYYY` as displayed in the shared sheet (`8/13/1982` proves month-first).
5. **Post Code** is `VARCHAR(10)` instead of the brief's `INT` (US/AU codes can start with 0). Everything else follows the brief's lengths.
6. **Stale_Member for members with no flight date** is NULL rather than TRUE/FALSE.
7. **Countries**: USA, India, Australia, Canada, Philippines have tables (the countries in the samples). Others are rejected as `COUNTRY_UNKNOWN` until a row is added to `CORE.REF_COUNTRY` and a table is created.
8. `Is_Active` domain assumed `A`/`I`; tier domain `SLV`/`GLD`/`PLT`.

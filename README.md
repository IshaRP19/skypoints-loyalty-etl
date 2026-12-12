# SkyPoints loyalty ETL

Reference solution for the *Data Craftsperson* technical assessment: split a global loyalty program's members into
per-country tables (Snowflake), derive `Age` and `Stale_Member`, apply **latest record wins** when a member moves
country, flatten a JSON redemption feed, and validate the data.

* **Snowflake SQL** in [`sql/`](sql) is the production design (set-based, incremental, scales to billions of rows).
* **Python** in [`src/loyalty_etl`](src/loyalty_etl) is a tested reference implementation of the same rules. It runs
  locally on the sample files, so the logic can be demonstrated and unit-tested without a Snowflake account.
* Design notes, assumptions, the data-issue log and scale considerations: [`docs/design.md`](docs/design.md).

## Run the demo

```bash
pip install -e ".[dev]"
pytest -q                       # 66 tests

python -m loyalty_etl.cli \
  --flat data/sample/members_20240115.txt --usa data/sample/USA.csv \
  --ind data/sample/IND.csv --aus data/sample/AUS.xlsx \
  --redemptions data/sample/redemptions_20240115.json \
  --as-of 2024-01-15 --out out/
```

Output (also committed under [`data/sample_output`](data/sample_output)): `staging.csv`, one `table_<country>.csv` per country,
`rejects.csv`, `dq_issues.csv`, `redemptions_flat.csv`, `redemptions_enriched.csv`.
Pass `--previous <earlier out dir>` to treat an earlier run's tables as the existing state (members who moved leave their old table).

## Deliverables -> where to look

| # | Deliverable | Snowflake | Python |
|---|---|---|---|
| 1 | DDL: raw/landing, staging, country tables | `sql/00_setup.sql`, `01_ddl_raw.sql`, `02_ddl_staging.sql`, `03_ddl_targets.sql` | - |
| 2 | Staging load, `Age`, `Stale_Member` | `sql/04_load_raw.sql`, `05_load_staging.sql` | `staging.py`, `dates.py` |
| 3 | Country split, latest record wins | `sql/06_transform_targets.sql` | `transform.py` |
| 4 | JSON flatten + join to members | `sql/07_redemptions.sql` | `redemptions.py` |
| 5 | Validations | `sql/08_validations.sql` (+ row rules in `05`) | `validation.py` |

## What the sample run shows

* 14 member rows staged (5 flat file + 3 each from USA / IND / AUS); 1 rejected (`Jonnathan`, enrollment date `2021-13-13`); 12 members loaded.
* **Mike** appears in the USA and AUS extracts; his newer AUS record wins, so he is only in `TABLE_AUSTRALIA`.
* Countries `PHIL` and `AU` are normalised to `PHL` and `AUS`.
* The two redemptions for member `223457` are flattened and joined to Elena (USA).
* 13 data-quality findings are logged ([`dq_issues.csv`](data/sample_output/dq_issues.csv)), including the leading zeros dropped from dates, the
  placeholder DOB, and member ids reused across the three country extracts.

## Honest limitations

* The SQL has been **syntax-checked** (parsed as Snowflake dialect in a test) but **not executed against a Snowflake account**.
  The Python implementation is what the tests exercise; the SQL mirrors it rule for rule.
* The country sample files were transcribed by hand from the shared viewer (IND dates as displayed, AUS as real Excel dates), so a raw
  export may differ slightly in formatting.
* Several rules rest on assumptions the brief does not settle (key = member name, DOB format, null handling). They are listed in
  [`docs/design.md`](docs/design.md#assumptions-and-open-questions) and are each a one-line change.

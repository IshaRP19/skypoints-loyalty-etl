import csv

from conftest import AS_OF, ROOT, SAMPLE
from loyalty_etl.cli import main
from loyalty_etl.pipeline import load_previous, run_pipeline, write_outputs


def names(res, table):
    return sorted(m.member_name for m in res.tables[table])


def test_sample_run_splits_members_and_applies_latest_wins(sample_sources):
    res = run_pipeline(sample_sources, [SAMPLE / "redemptions_20240115.json"], AS_OF)
    assert len(res.staged) == 14
    assert [m.member_name for m in res.rejected] == ["Jonnathan"]          # enrollment date 2021-13-13
    assert names(res, "TABLE_USA") == ["Elena", "John", "Sam"]             # Mike left: his newer record is in AUS
    assert names(res, "TABLE_INDIA") == ["Rahul", "Ravi", "Sameer", "Vikas"]
    assert names(res, "TABLE_AUSTRALIA") == ["Cristina", "Jacob", "Mike"]
    assert names(res, "TABLE_CANADA") == ["Nora"] and names(res, "TABLE_PHILIPPINES") == ["Mateo"]
    assert sum(len(v) for v in res.tables.values()) == 12                   # 14 staged - 1 rejected - 1 superseded Mike
    keys = [m.member_key for v in res.tables.values() for m in v]
    assert len(keys) == len(set(keys))                                      # a member is in exactly one table


def test_sample_run_reports_the_known_data_issues(sample_sources):
    res = run_pipeline(sample_sources, [SAMPLE / "redemptions_20240115.json"], AS_OF)
    found = {i.rule for i in res.issues}
    assert {"DATE_INVALID", "DATE_LEADING_ZERO_LOST", "COUNTRY_NONSTANDARD", "HEADER_LAYOUT_DRIFT",
            "MEMBER_ID_REUSED_ACROSS_SOURCES", "MEMBER_IN_MULTIPLE_COUNTRIES", "DOB_PLACEHOLDER_SUSPECTED"} <= found
    assert not any(i.rule.startswith("RECONCILE") for i in res.issues)


def test_redemptions_are_flattened_and_joined_to_members(sample_sources):
    res = run_pipeline(sample_sources, [SAMPLE / "redemptions_20240115.json"], AS_OF)
    assert [(r["txn_id"], r["member_name"], r["country_code"], r["member_found"]) for r in res.redemptions_enriched] == [
        ("RX10091", "Elena", "USA", True), ("RX10092", "Elena", "USA", True)]


def test_rerun_is_idempotent_and_detects_a_later_move(tmp_path, sample_sources):
    out = tmp_path / "run1"
    write_outputs(run_pipeline(sample_sources, [], AS_OF), out)
    again = run_pipeline(sample_sources, [], AS_OF, previous=load_previous(out))
    assert sum(len(v) for v in again.tables.values()) == 12 and again.moved == []

    # next day Sam (USA) flies from India and is reported by the IND extract
    ind = tmp_path / "IND.csv"
    ind.write_text("ID,Name,DOB,TierCode,EnrollmentDate,Individual or Corporate,Flight Date\n9,Sam,1/2/1990,PLT,6/15/2022,I,1/10/2024\n")
    day2 = run_pipeline([("ind", ind)], [], AS_OF, previous=load_previous(out))
    assert [m.member_name for m in day2.moved] == ["Sam"]
    assert "Sam" in names(day2, "TABLE_INDIA") and "Sam" not in names(day2, "TABLE_USA")


def test_cli_writes_all_outputs(tmp_path):
    out = tmp_path / "o"
    rc = main(["--flat", str(SAMPLE / "members_20240115.txt"), "--usa", str(SAMPLE / "USA.csv"),
               "--ind", str(SAMPLE / "IND.csv"), "--aus", str(SAMPLE / "AUS.xlsx"),
               "--redemptions", str(SAMPLE / "redemptions_20240115.json"), "--as-of", "2024-01-15", "--out", str(out)])
    assert rc == 0
    expected = {"staging", "rejects", "dq_issues", "redemptions_flat", "redemptions_enriched", "table_usa", "table_india",
                "table_australia", "table_canada", "table_philippines"}
    assert {p.stem for p in out.glob("*.csv")} == expected
    with (out / "staging.csv").open() as fh:
        rows = list(csv.DictReader(fh))
    elena = next(r for r in rows if r["member_name"] == "Elena")
    assert (elena["age"], elena["stale_member"]) == ("38", "TRUE")


def test_sql_files_parse_as_snowflake():
    import sqlglot
    files = sorted((ROOT / "sql").glob("*.sql"))
    assert files
    for f in files:
        sqlglot.parse(f.read_text(), dialect="snowflake")

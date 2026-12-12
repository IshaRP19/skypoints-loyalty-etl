from datetime import date

from conftest import AS_OF, SAMPLE
from loyalty_etl.parsers import parse_csv_extract, parse_flat_file, parse_xlsx_extract
from loyalty_etl.staging import to_staging


def test_flat_file_maps_columns_by_header_and_reports_missing_post_code():
    rows, issues = parse_flat_file(SAMPLE / "members_20240115.txt", AS_OF)
    assert [r.member_name for r in rows] == ["Elena", "Ravi", "Mateo", "Nora", "Jacob"]
    assert rows[0].country == "USA" and rows[0].dob == "03051985" and rows[0].post_code is None
    assert [i.rule for i in issues] == ["HEADER_LAYOUT_DRIFT"]


def test_flat_file_wrong_field_count_is_reported_not_fatal(tmp_path):
    p = tmp_path / "bad.txt"
    p.write_text("|H|Member_Name|Member_Id|Enrollment_Date\n|D|A|1|20200101\n|D|B|2\n|X|junk\n")
    rows, issues = parse_flat_file(p, AS_OF)
    assert len(rows) == 1
    assert {i.rule for i in issues} >= {"FIELD_COUNT_MISMATCH", "UNKNOWN_RECORD_TYPE"}


def test_country_extracts_are_mapped_to_canonical_fields():
    usa, _ = parse_csv_extract(SAMPLE / "USA.csv", "USA", "USA", AS_OF)
    ind, _ = parse_csv_extract(SAMPLE / "IND.csv", "IND", "IND", AS_OF)
    aus, _ = parse_xlsx_extract(SAMPLE / "AUS.xlsx", "AUS", "AUS", AS_OF)
    assert (usa[0].member_name, usa[0].tier_code, usa[0].enrollment_date) == ("Sam", "PLT", "6152022")
    assert ind[0].customer_type == "I" and ind[0].dob == "12/1/1998"
    assert aus[0].dob == "NULL" and aus[1].enrollment_date == "2021-13-13" and aus[1].dob == "1997-12-13"


def test_staging_derives_age_and_stale_flag():
    rows, _ = parse_flat_file(SAMPLE / "members_20240115.txt", AS_OF)
    s = to_staging(rows[0], AS_OF)
    assert s.dob == date(1985, 5, 3) and s.age == 38 and s.stale_member is True  # last flight 2012
    assert s.country_code == "USA" and s.member_key == "ELENA"


def test_staging_stale_boundary_uses_load_date():
    rows, _ = parse_csv_extract(SAMPLE / "IND.csv", "IND", "IND", AS_OF)  # Vikas flew 2022-06-15
    assert to_staging(rows[0], date(2022, 9, 13)).stale_member is False   # 90 days
    assert to_staging(rows[0], date(2022, 9, 14)).stale_member is True    # 91 days


def test_staging_normalises_country_aliases():
    rows, _ = parse_flat_file(SAMPLE / "members_20240115.txt", AS_OF)
    assert [to_staging(r, AS_OF).country_code for r in rows] == ["USA", "IND", "PHL", "CAN", "AUS"]

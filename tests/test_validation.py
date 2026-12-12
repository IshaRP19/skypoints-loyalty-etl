from datetime import date

from conftest import AS_OF
from loyalty_etl.models import RawMember
from loyalty_etl.staging import to_staging
from loyalty_etl.validation import reconcile_source_to_staging, validate_batch, validate_row


def raw(**kw):
    base = dict(source_system="FLAT", source_file="f.txt", line_no=2, batch_date=AS_OF, member_name="Ann", member_id="10",
                enrollment_date="20200101", last_flight_date="20230101", tier_code="GLD", country="USA", dob="01011990", is_active="A")
    base.update(kw)
    return RawMember(**base)


def rules(r, as_of=AS_OF):
    return {i.rule: i.severity for i in validate_row(r, to_staging(r, as_of), as_of)}


def test_clean_row_has_no_issues():
    assert rules(raw()) == {}


def test_mandatory_fields():
    for col in ("member_name", "member_id", "enrollment_date"):
        assert rules(raw(**{col: None})).get("MANDATORY_MISSING") == "ERROR"
        assert rules(raw(**{col: "  "})).get("MANDATORY_MISSING") == "ERROR"


def test_invalid_enrollment_is_error_but_invalid_optional_dates_are_warnings():
    assert rules(raw(enrollment_date="20211313"))["DATE_INVALID"] == "ERROR"
    assert rules(raw(last_flight_date="20230230"))["DATE_INVALID"] == "WARN"
    assert rules(raw(dob="99999999"))["DATE_INVALID"] == "WARN"


def test_date_logic():
    assert rules(raw(enrollment_date="20250101"))["ENROLLMENT_IN_FUTURE"] == "ERROR"
    assert "FLIGHT_BEFORE_ENROLLMENT" in rules(raw(last_flight_date="20190101"))
    assert "DOB_IN_FUTURE" in rules(raw(dob="01012030"))
    assert "AGE_IMPLAUSIBLE" in rules(raw(dob="01011800"))
    assert "ENROLLED_BEFORE_BIRTH" in rules(raw(dob="01012021"))


def test_leading_zero_lost_is_flagged_and_still_parsed():
    r = raw(dob="1011990")
    assert rules(r) == {"DATE_LEADING_ZERO_LOST": "WARN"}
    assert to_staging(r, AS_OF).dob == date(1990, 1, 1)


def test_country_unknown_is_error_and_nonstandard_is_warning():
    assert rules(raw(country="ZZ"))["COUNTRY_UNKNOWN"] == "ERROR"
    assert rules(raw(country=None))["COUNTRY_UNKNOWN"] == "ERROR"
    assert rules(raw(country="PHIL"))["COUNTRY_NONSTANDARD"] == "WARN"


def test_length_domain_and_format_rules():
    assert rules(raw(member_id="1" * 19))["LENGTH_EXCEEDED"] == "ERROR"
    assert rules(raw(member_name="x" * 256))["LENGTH_EXCEEDED"] == "ERROR"
    assert "TIER_UNKNOWN" in rules(raw(tier_code="XXX"))
    assert "ACTIVE_FLAG_UNKNOWN" in rules(raw(is_active="Z"))
    assert "MEMBER_ID_FORMAT" in rules(raw(member_id="AB1"))
    assert "WHITESPACE" in rules(raw(tier_code="GLD "))


def batch(*rows):
    staged = [to_staging(r, AS_OF) for r in rows]
    return {i.rule for i in validate_batch(list(rows), staged)}


def test_key_uniqueness_within_file():
    assert "KEY_DUPLICATE" in batch(raw(line_no=2), raw(line_no=3, member_id="11"))
    assert "KEY_DUPLICATE" in batch(raw(member_name="ann ", line_no=2), raw(member_name="ANN", line_no=3, member_id="11"))  # case/space-insensitive
    assert "MEMBER_ID_DUPLICATE" in batch(raw(member_name="A"), raw(member_name="B"))
    assert "KEY_DUPLICATE" not in batch(raw(member_name="A"), raw(member_name="B", member_id="11"))


def test_member_id_reuse_across_sources_and_country_move():
    a = raw(source_system="USA", source_file="USA.csv", member_name="Sam", member_id="1", country="USA")
    b = raw(source_system="IND", source_file="IND.csv", member_name="Vikas", member_id="1", country="IND")
    assert "MEMBER_ID_REUSED_ACROSS_SOURCES" in batch(a, b)
    moved = raw(source_system="AUS", source_file="AUS.csv", member_name="Sam", member_id="9", country="AUS")
    assert "MEMBER_IN_MULTIPLE_COUNTRIES" in batch(a, moved)


def test_placeholder_dob_detected_only_when_dominant():
    same = [raw(member_name=f"M{i}", member_id=str(i), dob="03051985") for i in range(5)]
    assert "DOB_PLACEHOLDER_SUSPECTED" in batch(*same)
    mixed = [raw(member_name=f"M{i}", member_id=str(i), dob=f"0{i + 1}051985") for i in range(5)]
    assert "DOB_PLACEHOLDER_SUSPECTED" not in batch(*mixed)


def test_reconciliation_catches_silent_column_loss():
    """The brief's staging table has Agent_Name NULL for 4 of the 5 rows that carry 'Sam' in the file."""
    rows = [raw(member_name=f"M{i}", member_id=str(i), agent_name="Sam") for i in range(5)]
    staged = [to_staging(r, AS_OF) for r in rows]
    assert reconcile_source_to_staging(rows, staged) == []
    for s in staged[1:]:
        s.agent_name = None
    (issue,) = reconcile_source_to_staging(rows, staged)
    assert issue.rule == "RECONCILE_COLUMN_LOSS" and "agent_name: 5 non-null in source but 1" in issue.message
    assert reconcile_source_to_staging(rows, staged[:3])[0].rule == "RECONCILE_ROW_COUNT"

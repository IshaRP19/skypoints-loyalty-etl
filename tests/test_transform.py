from datetime import date

from conftest import AS_OF
from loyalty_etl.models import StagingMember
from loyalty_etl.transform import latest_record_wins, route_members


def rec(name, country, flight, batch=AS_OF, line=1, enroll=date(2020, 1, 1)):
    return StagingMember(member_key=name.upper(), member_name=name, member_id="1", enrollment_date=enroll,
                         last_flight_date=flight, tier_code="GLD", agent_name=None, state=None, country_raw=country,
                         country_code=country, post_code=None, dob=None, is_active=None, customer_type=None,
                         age=None, stale_member=None, source_system="X", source_file="f", line_no=line, batch_date=batch)


def test_latest_flight_wins_when_member_moved():
    usa, aus = rec("Mike", "USA", date(2021, 12, 30)), rec("Mike", "AUS", date(2022, 8, 1))
    for order in ([usa, aus], [aus, usa]):           # input order must not matter
        (w,) = latest_record_wins(order)
        assert w.country_code == "AUS"


def test_null_flight_date_loses_to_dated_record():
    (w,) = latest_record_wins([rec("A", "USA", None), rec("A", "IND", date(2020, 1, 1))])
    assert w.country_code == "IND"


def test_tie_on_flight_date_uses_newer_batch_then_file_position():
    old, new = rec("A", "USA", date(2022, 1, 1), batch=date(2024, 1, 1)), rec("A", "IND", date(2022, 1, 1), batch=date(2024, 1, 2))
    assert latest_record_wins([new, old])[0].country_code == "IND"
    a, b = rec("A", "USA", date(2022, 1, 1), line=1), rec("A", "IND", date(2022, 1, 1), line=2)
    assert latest_record_wins([a, b])[0].country_code == "IND"


def test_member_leaves_old_country_table_and_older_late_arrival_is_ignored():
    day1, _ = route_members([rec("Mike", "USA", date(2021, 12, 30))])
    assert [m.member_name for m in day1["TABLE_USA"]] == ["Mike"]
    existing = day1["TABLE_USA"]

    day2, moved = route_members([rec("Mike", "AUS", date(2022, 8, 1), batch=date(2024, 1, 16))], existing)
    assert day2["TABLE_USA"] == [] and [m.member_name for m in day2["TABLE_AUSTRALIA"]] == ["Mike"]
    assert [m.member_name for m in moved] == ["Mike"]

    # a stale USA record re-delivered later must not pull him back
    day3, moved3 = route_members([rec("Mike", "USA", date(2021, 12, 30), batch=date(2024, 1, 17))], day2["TABLE_AUSTRALIA"])
    assert day3["TABLE_USA"] == [] and len(day3["TABLE_AUSTRALIA"]) == 1 and moved3 == []


def test_every_table_is_present_even_when_empty():
    tables, _ = route_members([])
    assert set(tables) == {"TABLE_USA", "TABLE_INDIA", "TABLE_AUSTRALIA", "TABLE_CANADA", "TABLE_PHILIPPINES"}

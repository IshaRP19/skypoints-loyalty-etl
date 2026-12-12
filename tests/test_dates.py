from datetime import date

import pytest

from loyalty_etl.dates import clean, compute_age, is_stale, leading_zero_lost, parse_date


@pytest.mark.parametrize("raw,fmt,expected", [
    ("20121013", "YYYYMMDD", date(2012, 10, 13)),
    ("20121313", "YYYYMMDD", None),                       # month 13
    ("2012101", "YYYYMMDD", None),                        # wrong length
    ("6152022", "MMDDYYYY_NOPAD", date(2022, 6, 15)),     # leading zero lost
    ("12282021", "MMDDYYYY_NOPAD", date(2021, 12, 28)),
    ("1052022", "MMDDYYYY_NOPAD", date(2022, 1, 5)),      # day is always 2 digits -> Jan 5, not Oct 5
    ("3051985", "DDMMYYYY_NOPAD", date(1985, 5, 3)),
    ("03051985", "DDMMYYYY_NOPAD", date(1985, 5, 3)),
    ("8/13/1982", "M/D/YYYY", date(1982, 8, 13)),
    ("13/8/1982", "M/D/YYYY", None),
    ("2022-05-11", "YYYY-MM-DD", date(2022, 5, 11)),
    ("2021-13-13", "YYYY-MM-DD", None),
    ("NULL", "YYYY-MM-DD", None),
    ("", "YYYYMMDD", None),
    (None, "YYYYMMDD", None),
    ("20230230", "YYYYMMDD", None),                       # 30 Feb
])
def test_parse_date(raw, fmt, expected):
    assert parse_date(raw, fmt) == expected


def test_unknown_format_raises():
    with pytest.raises(ValueError):
        parse_date("x", "DD-MM")


def test_leading_zero_detection():
    assert leading_zero_lost("3051985", "DDMMYYYY_NOPAD")
    assert not leading_zero_lost("03051985", "DDMMYYYY_NOPAD")
    assert not leading_zero_lost("3051985", "YYYYMMDD")


def test_clean_null_tokens():
    assert clean("  NULL ") is None and clean(" x ") == "x" and clean("n/a") is None


@pytest.mark.parametrize("dob,as_of,age", [
    (date(1985, 5, 3), date(2024, 1, 15), 38),    # birthday not reached yet
    (date(1985, 5, 3), date(2024, 5, 3), 39),     # on the birthday
    (date(1985, 5, 3), date(2024, 5, 2), 38),     # day before
    (date(2000, 2, 29), date(2023, 2, 28), 22),   # leap-day birth
    (date(2000, 2, 29), date(2023, 3, 1), 23),
    (None, date(2024, 1, 1), None),
    (date(2030, 1, 1), date(2024, 1, 1), None),   # future DOB
])
def test_age(dob, as_of, age):
    assert compute_age(dob, as_of) == age


@pytest.mark.parametrize("flight,stale", [
    (date(2023, 10, 17), False),   # exactly 90 days before 2024-01-15 -> not stale (needs > 90)
    (date(2023, 10, 16), True),    # 91 days
    (date(2024, 1, 15), False),
    (date(2024, 2, 1), False),     # future flight
    (None, None),
])
def test_stale(flight, stale):
    assert (date(2024, 1, 15) - date(2023, 10, 17)).days == 90
    assert is_stale(flight, date(2024, 1, 15)) is stale

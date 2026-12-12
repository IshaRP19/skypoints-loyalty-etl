"""Business rules and reference data. Mirrors CORE.REF_* in sql/00_setup.sql."""
from __future__ import annotations

STALE_AFTER_DAYS = 90

TIER_CODES = frozenset({"SLV", "GLD", "PLT"})
ACTIVE_FLAGS = frozenset({"A", "I"})
REDEMPTION_STATUSES = frozenset({"COMPLETED", "PENDING", "FAILED", "CANCELLED", "REVERSED"})

# every spelling seen in the feeds -> canonical code
COUNTRY_ALIASES = {
    "USA": "USA", "US": "USA",
    "IND": "IND", "IN": "IND",
    "AUS": "AUS", "AU": "AUS",
    "CAN": "CAN", "CA": "CAN",
    "PHL": "PHL", "PHIL": "PHL", "PH": "PHL",
}
# canonical code -> target table
TARGET_TABLES = {
    "USA": "TABLE_USA",
    "IND": "TABLE_INDIA",
    "AUS": "TABLE_AUSTRALIA",
    "CAN": "TABLE_CANADA",
    "PHL": "TABLE_PHILIPPINES",
}
ISO3_ALIASES = frozenset(COUNTRY_ALIASES.values())  # canonical spellings

NULL_TOKENS = frozenset({"", "NULL", "N/A", "NA", "NONE"})

# field lengths from the brief
MAX_LEN = {
    "member_name": 255, "member_id": 18, "tier_code": 5, "agent_name": 255,
    "state": 5, "country": 5, "post_code": 5, "is_active": 1,
}

# columns the brief says the flat file carries (header record)
EXPECTED_FLAT_COLUMNS = [
    "member_name", "member_id", "enrollment_date", "last_flight_date", "tier_code",
    "agent_name", "state", "country", "post_code", "dob", "is_active",
]

# date format per source system and column (see STG.PARSE_DATE in sql/02_ddl_staging.sql)
SOURCE_DATE_FORMATS = {
    "FLAT": {"enrollment_date": "YYYYMMDD", "last_flight_date": "YYYYMMDD", "dob": "DDMMYYYY_NOPAD"},
    "USA": {"enrollment_date": "MMDDYYYY_NOPAD", "last_flight_date": "MMDDYYYY_NOPAD", "dob": "MMDDYYYY_NOPAD"},
    "IND": {"enrollment_date": "M/D/YYYY", "last_flight_date": "M/D/YYYY", "dob": "M/D/YYYY"},
    "AUS": {"enrollment_date": "YYYY-MM-DD", "last_flight_date": "YYYY-MM-DD", "dob": "YYYY-MM-DD"},
}

AGE_MAX_PLAUSIBLE = 120

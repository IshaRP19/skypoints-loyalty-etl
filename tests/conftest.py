from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "data" / "sample"
AS_OF = date(2024, 1, 15)


@pytest.fixture
def sample_sources():
    return [("flat", SAMPLE / "members_20240115.txt"), ("usa", SAMPLE / "USA.csv"),
            ("ind", SAMPLE / "IND.csv"), ("aus", SAMPLE / "AUS.xlsx")]

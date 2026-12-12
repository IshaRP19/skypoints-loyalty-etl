"""python -m loyalty_etl.cli --flat data/sample/members_20240115.txt --usa ... --out out/"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from .pipeline import load_previous, run_pipeline, summary, write_outputs


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Split members into country tables and flatten redemptions.")
    for kind in ("flat", "usa", "ind", "aus"):
        p.add_argument(f"--{kind}", action="append", default=[], type=Path, help=f"{kind.upper()} member file (repeatable)")
    p.add_argument("--redemptions", action="append", default=[], type=Path, help="JSON redemption feed (repeatable)")
    p.add_argument("--as-of", type=date.fromisoformat, default=date.today(), help="load date used for Age / Stale_Member (YYYY-MM-DD)")
    p.add_argument("--out", type=Path, default=Path("out"))
    p.add_argument("--previous", type=Path, help="directory of an earlier run; its country tables are the existing state")
    a = p.parse_args(argv)

    sources = [(k, path) for k in ("flat", "usa", "ind", "aus") for path in getattr(a, k)]
    if not sources:
        p.error("give at least one member file")
    previous = load_previous(a.previous) if a.previous else None
    res = run_pipeline(sources, a.redemptions, a.as_of, previous)
    write_outputs(res, a.out)
    print(summary(res))
    print(f"outputs written to {a.out}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

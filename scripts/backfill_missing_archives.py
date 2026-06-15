"""Legacy wrapper for provider-backed score prediction archive backfill."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))


def fix_no_odds_cases(verbose: bool = True) -> list[str]:
    raise RuntimeError(
        "Synthetic no-odds backfill is retired for active jobs; use provider-backed predict:backfill instead."
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backfill missing WC score prediction archives.")
    parser.add_argument("--db", help="SQLite database path override.")
    parser.add_argument("--dry-run", action="store_true", help="Preview provider-backed backfill candidates.")
    parser.add_argument("--match-id", help="Limit provider-backed backfill to one match.")
    args = parser.parse_args(argv)

    import wc_jobs

    options: dict[str, Any] = {"dry_run": args.dry_run}
    if args.match_id:
        options["match_id"] = args.match_id
    if args.db:
        options["db"] = args.db

    result = wc_jobs.run_task("predict:backfill", trigger="legacy_script", options=options)
    print(f"predict:backfill {result['status']}")
    print(json.dumps(result.get("summary") or {}, ensure_ascii=False, sort_keys=True))
    if result.get("error"):
        print(f"{result['error']['code']}: {result['error']['message']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

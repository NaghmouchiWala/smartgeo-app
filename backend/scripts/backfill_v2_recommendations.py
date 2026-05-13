from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv


BACKEND_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(dotenv_path=BACKEND_ROOT / ".env")

if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.v2_backfill import run_v2_recommendations_backfill  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill SmartGEO V2 recommendation grouping fields for one project.")
    parser.add_argument("--project-id", required=True, help="Project id to backfill. Global backfill is intentionally unsupported.")
    parser.add_argument("--apply", action="store_true", help="Apply updates. Omit for dry-run.")
    parser.add_argument("--dry-run", action="store_true", help="Explicit dry-run mode. This is the default.")
    parser.add_argument("--limit", type=int, default=None, help="Optional action limit for a first pass.")
    args = parser.parse_args()

    report = run_v2_recommendations_backfill(project_id=args.project_id, apply=bool(args.apply), limit=args.limit)
    print(json.dumps(report, indent=2, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

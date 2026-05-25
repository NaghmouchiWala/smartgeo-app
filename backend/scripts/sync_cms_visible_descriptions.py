from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from dotenv import load_dotenv


BACKEND_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(dotenv_path=BACKEND_ROOT / ".env")

if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.cms_visible_descriptions import sync_cms_visible_descriptions_for_meta_actions  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Read visible CMS descriptions for pages with meta description recommendations. "
            "This never writes to the CMS; --apply only updates SmartGEO local facts."
        )
    )
    parser.add_argument("--project-id", required=True, help="Project id to sync. Global sync is intentionally unsupported.")
    parser.add_argument("--apply", action="store_true", help="Update local SmartGEO facts. Omit for dry-run.")
    parser.add_argument("--dry-run", action="store_true", help="Explicit dry-run mode. This is the default.")
    parser.add_argument("--limit", type=int, default=None, help="Optional page/action limit for a first pass.")
    args = parser.parse_args()

    report = asyncio.run(
        sync_cms_visible_descriptions_for_meta_actions(
            project_id=args.project_id,
            apply=bool(args.apply),
            limit=args.limit,
        )
    )
    print(json.dumps(report, indent=2, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

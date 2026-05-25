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

from app.services.meta_description_draft_refresh import (  # noqa: E402
    apply_meta_description_draft_refresh_changes,
    refresh_meta_description_drafts,
    refresh_meta_description_drafts_with_llm,
)
from app.services.actions import SCAN_SCOPE_LATEST_COMPLETED, PRIORITIZED_SCAN_SCOPES  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Refresh weak generated meta description drafts for one project without touching the CMS."
    )
    parser.add_argument("--project-id", required=True, help="Project id to refresh. Global refresh is intentionally unsupported.")
    parser.add_argument("--apply", action="store_true", help="Apply updates. Omit for dry-run.")
    parser.add_argument("--dry-run", action="store_true", help="Explicit dry-run mode. This is the default.")
    parser.add_argument("--limit", type=int, default=None, help="Optional action limit for a first pass.")
    parser.add_argument("--llm", action="store_true", help="Use the configured LLM to rewrite weak drafts before gating.")
    parser.add_argument(
        "--max-llm-attempts",
        type=int,
        default=8,
        help="Maximum LLM calls for this run. Deterministic candidates are still checked for every scanned action.",
    )
    parser.add_argument(
        "--llm-timeout-seconds",
        type=float,
        default=25.0,
        help="Per-call LLM timeout in seconds. Timed-out candidates stay in Safety hold.",
    )
    parser.add_argument(
        "--allow-provider-fallback",
        action="store_true",
        help="Allow configured LLM provider fallback during this run. Disabled by default for clean dry-run diagnostics.",
    )
    parser.add_argument(
        "--scan-scope",
        choices=sorted(PRIORITIZED_SCAN_SCOPES),
        default=SCAN_SCOPE_LATEST_COMPLETED,
        help="Recommendation scope to refresh. Defaults to the same latest completed scan shown in the UI.",
    )
    parser.add_argument(
        "--apply-report",
        type=Path,
        default=None,
        help="Revalidate and optionally apply exact change_traces from a reviewed dry-run JSON report.",
    )
    args = parser.parse_args()

    if args.apply_report:
        report_data = json.loads(args.apply_report.read_text(encoding="utf-8-sig"))
        changes = report_data.get("change_traces")
        if not isinstance(changes, list):
            raise SystemExit("--apply-report must point to a JSON report with a change_traces list")
        report = apply_meta_description_draft_refresh_changes(
            project_id=args.project_id,
            changes=changes,
            apply=bool(args.apply),
            limit=args.limit,
            scan_scope=args.scan_scope,
        )
    elif args.llm:
        report = asyncio.run(
            refresh_meta_description_drafts_with_llm(
                project_id=args.project_id,
                apply=bool(args.apply),
                limit=args.limit,
                max_llm_attempts=args.max_llm_attempts,
                llm_timeout_seconds=args.llm_timeout_seconds,
                scan_scope=args.scan_scope,
                allow_provider_fallback=args.allow_provider_fallback,
            )
        )
    else:
        report = refresh_meta_description_drafts(
            project_id=args.project_id,
            apply=bool(args.apply),
            limit=args.limit,
            scan_scope=args.scan_scope,
        )
    print(json.dumps(report, indent=2, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

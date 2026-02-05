"""
Backfill project_id into collections that are keyed by page_id.

Sprint 4 -> Sprint 4 fixes:
- page_features / page_features_history
- page_audits / page_audits_history
- gsc_metrics_latest / gsc_metrics_history

Why:
  - Enables safe multi-tenant listing/filtering by project_id
  - Improves query performance (compound indexes include project_id)

Usage:
    cd backend
    python scripts/backfill_project_id_fields.py            # dry run
    python scripts/backfill_project_id_fields.py --apply    # apply updates
"""

from __future__ import annotations

import argparse
import os
from datetime import datetime, timezone
from typing import Iterable

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import MongoClient, UpdateOne


DEFAULT_MONGO_URI = "mongodb://localhost:27017"
DEFAULT_DB_NAME = "seo_optimizer"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _is_missing_project_id(doc: dict) -> bool:
    return ("project_id" not in doc) or (doc.get("project_id") in (None, ""))


def _iter_missing_project_docs(col) -> Iterable[dict]:
    return col.find(
        {
            "$or": [
                {"project_id": {"$exists": False}},
                {"project_id": None},
                {"project_id": ""},
            ]
        },
        {"page_id": 1},
    )


def backfill(dry_run: bool = True) -> None:
    mongo_uri = os.getenv("MONGO_URI", DEFAULT_MONGO_URI)
    db_name = os.getenv("MONGO_DB", DEFAULT_DB_NAME)

    client = MongoClient(mongo_uri)
    db = client[db_name]

    pages = db["pages"]
    targets = [
        "page_features",
        "page_features_history",
        "page_audits",
        "page_audits_history",
        "gsc_metrics_latest",
        "gsc_metrics_history",
    ]

    print(f"Mongo: db={db_name}, uri={mongo_uri}")
    print(f"{'DRY RUN' if dry_run else 'APPLY'} - backfilling project_id")
    print("-" * 72)

    now = _utc_now()

    for name in targets:
        col = db[name]
        missing_count = col.count_documents(
            {
                "$or": [
                    {"project_id": {"$exists": False}},
                    {"project_id": None},
                    {"project_id": ""},
                ]
            }
        )
        print(f"{name}: {missing_count} docs missing project_id")
        if missing_count == 0:
            continue

        ops: list[UpdateOne] = []
        skipped_invalid_page_id = 0
        skipped_missing_page = 0

        for doc in _iter_missing_project_docs(col):
            page_id = doc.get("page_id")
            if not page_id:
                continue
            try:
                page_oid = ObjectId(page_id)
            except (InvalidId, TypeError):
                skipped_invalid_page_id += 1
                continue

            page = pages.find_one({"_id": page_oid}, {"project_id": 1})
            if not page or not page.get("project_id"):
                skipped_missing_page += 1
                continue

            ops.append(
                UpdateOne(
                    {"_id": doc["_id"]},
                    {"$set": {"project_id": page["project_id"], "backfilled_at": now}},
                )
            )

            if len(ops) >= 1000:
                if not dry_run:
                    col.bulk_write(ops, ordered=False)
                ops.clear()

        if ops:
            if not dry_run:
                col.bulk_write(ops, ordered=False)

        print(
            f"  - prepared_updates={missing_count - skipped_invalid_page_id - skipped_missing_page}"
            f", skipped_invalid_page_id={skipped_invalid_page_id}"
            f", skipped_missing_page={skipped_missing_page}"
        )

    print("-" * 72)
    print("Done.")
    client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backfill project_id fields for page_id-keyed collections")
    parser.add_argument("--apply", action="store_true", help="Apply updates (default: dry-run)")
    args = parser.parse_args()

    backfill(dry_run=not args.apply)

"""
Migration script: Assign project_id to orphan pages and actions.

Run this ONCE after Sprint 4 if you have existing data without project_id.

Usage:
    cd backend
    python scripts/migrate_orphan_data.py --project-id <PROJECT_ID>
"""
import argparse
from datetime import datetime, timezone

from pymongo import MongoClient
from bson import ObjectId

# Connect to MongoDB (adjust if needed)
MONGO_URI = "mongodb://localhost:27017"
DB_NAME = "seo_optimizer"


def migrate_orphan_data(project_id: str, dry_run: bool = True):
    """
    Find all pages and actions without project_id and assign them to the given project.
    """
    client = MongoClient(MONGO_URI)
    db = client[DB_NAME]
    
    # Validate project exists
    project = db["projects"].find_one({"_id": ObjectId(project_id)})
    if not project:
        print(f"❌ Project {project_id} not found!")
        return
    
    print(f"✅ Found project: {project['name']} ({project['base_url']})")
    print(f"{'🔍 DRY RUN' if dry_run else '🔧 APPLYING CHANGES'}...")
    print("-" * 50)
    
    now = datetime.now(timezone.utc)
    
    # 1. Migrate pages
    orphan_pages = list(db["pages"].find({
        "$or": [
            {"project_id": {"$exists": False}},
            {"project_id": None},
            {"project_id": ""},
        ]
    }))
    
    print(f"📄 Found {len(orphan_pages)} orphan pages")
    
    if not dry_run and orphan_pages:
        result = db["pages"].update_many(
            {
                "$or": [
                    {"project_id": {"$exists": False}},
                    {"project_id": None},
                    {"project_id": ""},
                ]
            },
            {
                "$set": {
                    "project_id": project_id,
                    "updated_at": now,
                }
            }
        )
        print(f"   ✅ Updated {result.modified_count} pages")
    
    # 2. Migrate actions
    orphan_actions = list(db["actions"].find({
        "$or": [
            {"project_id": {"$exists": False}},
            {"project_id": None},
            {"project_id": ""},
        ]
    }))
    
    print(f"⚡ Found {len(orphan_actions)} orphan actions")
    
    if not dry_run and orphan_actions:
        result = db["actions"].update_many(
            {
                "$or": [
                    {"project_id": {"$exists": False}},
                    {"project_id": None},
                    {"project_id": ""},
                ]
            },
            {
                "$set": {
                    "project_id": project_id,
                    "updated_at": now,
                }
            }
        )
        print(f"   ✅ Updated {result.modified_count} actions")
    
    # 3. Summary
    print("-" * 50)
    if dry_run:
        print("🔍 DRY RUN complete. Run with --apply to make changes.")
    else:
        print("✅ Migration complete!")
    
    client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Migrate orphan data to a project")
    parser.add_argument("--project-id", required=True, help="Target project ID")
    parser.add_argument("--apply", action="store_true", help="Actually apply changes (default is dry-run)")
    
    args = parser.parse_args()
    
    migrate_orphan_data(
        project_id=args.project_id,
        dry_run=not args.apply,
    )

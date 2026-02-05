from __future__ import annotations

from bson import ObjectId

from app.services.gsc import get_gsc_metrics_bulk
from app.services.mongo import get_db


def test_gsc_bulk_filters_by_project_id(test_env):
    db = get_db()
    col = db["gsc_metrics_latest"]

    project_a = str(ObjectId())
    project_b = str(ObjectId())
    page_a = str(ObjectId())
    page_b = str(ObjectId())

    col.insert_many(
        [
            {
                "page_id": page_a,
                "url": "https://a.example",
                "project_id": project_a,
                "clicks": 5.0,
                "impressions": 50.0,
            },
            {
                "page_id": page_b,
                "url": "https://b.example",
                "project_id": project_b,
                "clicks": 3.0,
                "impressions": 30.0,
            },
        ]
    )

    result = get_gsc_metrics_bulk([page_a, page_b], project_id=project_a, db=db)
    assert set(result.keys()) == {page_a}

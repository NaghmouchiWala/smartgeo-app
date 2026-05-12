from __future__ import annotations

from bson import ObjectId

from app.services.features import update_internal_link_graph


class _Collection:
    def __init__(self, docs):
        self.docs = list(docs)

    def update_one(self, query, update):
        for doc in self.docs:
            if all(doc.get(key) == value for key, value in query.items()):
                doc.update(update.get("$set", {}))
                return


class _Db(dict):
    def __init__(self, docs):
        super().__init__()
        self["page_features"] = _Collection(docs)


def test_update_internal_link_graph_counts_known_crawl_edges_only():
    project_id = str(ObjectId())
    product_page_id = str(ObjectId())
    category_page_id = str(ObjectId())
    blog_page_id = str(ObjectId())
    db = _Db(
        [
            {"project_id": project_id, "page_id": product_page_id, "url": "https://example.com/products/a"},
            {"project_id": project_id, "page_id": category_page_id, "url": "https://example.com/category/shoes"},
            {"project_id": project_id, "page_id": blog_page_id, "url": "https://example.com/blog/guide"},
        ]
    )

    stats = update_internal_link_graph(
        project_id=project_id,
        pages=[
            {
                "page_id": category_page_id,
                "url": "https://example.com/category/shoes",
                "outgoing_urls": ["https://example.com/products/a", "https://example.com/not-crawled"],
            },
            {
                "page_id": blog_page_id,
                "url": "https://example.com/blog/guide",
                "outgoing_urls": ["https://example.com/products/a#details"],
            },
            {"page_id": product_page_id, "url": "https://example.com/products/a", "outgoing_urls": []},
        ],
        db=db,
    )

    product = next(doc for doc in db["page_features"].docs if doc["page_id"] == product_page_id)
    category = next(doc for doc in db["page_features"].docs if doc["page_id"] == category_page_id)

    assert stats == {"pages": 3, "edges": 2}
    assert product["internal_inlinks"] == 2
    assert product["inlinks_count"] == 2
    assert [item["page_id"] for item in product["internal_link_source_candidates"]] == [
        blog_page_id,
        category_page_id,
    ]
    assert category["internal_outlinks"] == 1
    assert category["outlinks_count"] == 1

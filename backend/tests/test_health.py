from __future__ import annotations


def test_health_includes_mongo_primary_and_set(client):
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert "mongo_primary" in body
    assert isinstance(body["mongo_primary"], bool)
    assert "mongo_set" in body

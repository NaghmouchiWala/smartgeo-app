from __future__ import annotations

from app.services import embedding_service


def test_compute_embedding_has_stable_dimension(monkeypatch):
    monkeypatch.setattr(embedding_service, "_load_model", lambda: None)
    vector = embedding_service.compute_embedding("SEO and GEO content sample")
    assert isinstance(vector, list)
    assert len(vector) == 384


def test_compute_similarity_is_symmetric_and_bounded(monkeypatch):
    monkeypatch.setattr(embedding_service, "_load_model", lambda: None)
    a = "Canonical tags improve indexing consistency."
    b = "Canonical tags improve indexing consistency."
    left = embedding_service.compute_similarity(a, b)
    right = embedding_service.compute_similarity(b, a)
    assert 0.0 <= left <= 1.0
    assert 0.0 <= right <= 1.0
    assert left == right

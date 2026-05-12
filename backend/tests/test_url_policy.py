from __future__ import annotations

from app.services.url_policy import normalize_candidate_url


def test_normalize_candidate_url_collapses_duplicate_path_slashes():
    assert (
        normalize_candidate_url("https://tdiscount.tn/produit//scolaire-bureautique-autres-categories-2/item/")
        == "https://tdiscount.tn/produit/scolaire-bureautique-autres-categories-2/item"
    )


def test_normalize_candidate_url_preserves_scheme_separator():
    assert normalize_candidate_url("https://tdiscount.tn//produit//item") == "https://tdiscount.tn/produit/item"

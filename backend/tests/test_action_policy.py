from __future__ import annotations

from app.services.action_policy import should_suppress_action_recommendations


def test_suppresses_low_value_theme_and_demo_routes():
    assert should_suppress_action_recommendations("https://tdiscount.tn/shop-carousel")
    assert should_suppress_action_recommendations("https://tdiscount.tn/home-with-ajax")
    assert should_suppress_action_recommendations("https://tdiscount.tn/your-recent-viewed")
    assert should_suppress_action_recommendations("https://tdiscount.tn/blog/page/2")
    assert should_suppress_action_recommendations("https://tdiscount.tn/2017/12/15")
    assert should_suppress_action_recommendations("https://tdiscount.tn/tag/internet")
    assert should_suppress_action_recommendations("https://tdiscount.tn/category/technology")


def test_keeps_real_commerce_product_and_category_routes():
    assert not should_suppress_action_recommendations("https://tdiscount.tn/produit/electromenager/lave-vaisselle/product")
    assert not should_suppress_action_recommendations("https://tdiscount.tn/categorie-produit/electromenager")

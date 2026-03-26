from __future__ import annotations

from app.services.cms_factory import build_cms_client_from_credentials
from app.services.cms_prestashop import PrestaShopClient
from app.services.cms_shopify import ShopifyClient
from app.services.cms_wordpress import WordPressClient


def test_build_cms_client_from_credentials_wordpress():
    client = build_cms_client_from_credentials(
        connection={"cms_type": "wordpress", "base_url": "https://example.com"},
        credentials={"username": "admin", "app_password": "secret"},
    )

    assert isinstance(client, WordPressClient)


def test_build_cms_client_from_credentials_shopify():
    client = build_cms_client_from_credentials(
        connection={"cms_type": "shopify", "base_url": "https://store.example.com"},
        credentials={"access_token": "token"},
    )

    assert isinstance(client, ShopifyClient)


def test_build_cms_client_from_credentials_prestashop():
    client = build_cms_client_from_credentials(
        connection={"cms_type": "prestashop", "base_url": "https://shop.example.com"},
        credentials={"api_key": "token", "language_id": "1", "shop_id": "2", "ps_version": "8.1"},
    )

    assert isinstance(client, PrestaShopClient)
    assert client.language_id == 1
    assert client.shop_id == 2
    assert client.ps_version == "8.1"

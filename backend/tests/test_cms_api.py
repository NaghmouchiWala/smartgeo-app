from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
import zipfile

from bson import ObjectId
import httpx

from app.services.mongo import get_db


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _signup(client, *, name: str, email: str, password: str) -> dict:
    res = client.post("/auth/signup", json={"name": name, "email": email, "password": password})
    assert res.status_code == 201, res.text
    return res.json()


def _create_project(client, *, token: str, name: str, base_url: str) -> str:
    res = client.post("/projects", headers=_auth_headers(token), json={"name": name, "base_url": base_url})
    assert res.status_code == 201, res.text
    return res.json()["id"]


class _FakeWordPressClient:
    def __init__(self, *, base_url: str, username: str, app_password: str):
        self.base_url = base_url
        self.username = username
        self.app_password = app_password

    async def test_connection(self):
        return {"connected": True, "user": "wp-user", "capabilities": ["read_posts", "read_pages"]}

    async def list_posts(self, *, page: int = 1, per_page: int = 100):
        if page > 1:
            return [], 1
        return [
            {
                "id": 101,
                "slug": "post-1",
                "title": {"rendered": "Post 1"},
                "modified_gmt": "2026-02-01T10:20:30Z",
                "link": "https://example.com/blog/post-1",
            }
        ], 1

    async def list_pages(self, *, page: int = 1, per_page: int = 100):
        if page > 1:
            return [], 1
        return [
            {
                "id": 202,
                "slug": "unmatched-page",
                "title": {"rendered": "Unmatched"},
                "modified_gmt": "2026-02-01T10:20:30Z",
                "link": "https://example.com/unmatched-page",
            }
        ], 1

    async def get_resource(self, resource_type: str, resource_id: str):
        return {
            "id": int(resource_id),
            "title": {"rendered": "Old Title"},
            "content": {"rendered": "Old Content"},
            "excerpt": {"rendered": "Old Meta"},
        }

    async def aclose(self):
        return None

    @staticmethod
    def extract_mapping_fields(resource: dict, resource_type: str):
        return {
            "cms_type": "wordpress",
            "cms_resource_type": resource_type,
            "cms_resource_id": str(resource["id"]),
            "cms_resource_slug": str(resource.get("slug") or ""),
            "cms_title": str((resource.get("title") or {}).get("rendered") or ""),
            "cms_updated_at": datetime.now(timezone.utc),
            "url": str(resource.get("link") or ""),
        }


class _FakeWooWordPressClient(_FakeWordPressClient):
    async def test_connection(self):
        return {"connected": True, "user": "wp-user", "capabilities": ["posts", "pages", "products"]}

    async def get_store_currency(self):
        return "TND"

    async def list_products(self, *, page: int = 1, per_page: int = 100):
        if page > 1:
            return [], 1
        return [
            {
                "id": 303,
                "slug": "galaxy-s25",
                "name": "Galaxy S25",
                "date_modified_gmt": "2026-02-01T10:20:30Z",
                "permalink": "https://example.com/product/galaxy-s25",
                "price": "1299.900",
                "regular_price": "1399.900",
                "sale_price": "1299.900",
                "stock_status": "instock",
                "short_description": "<p>Smartphone Android avec ecran AMOLED et format compact.</p>",
            }
        ], 1

    async def get_resource(self, resource_type: str, resource_id: str):
        if resource_type == "product":
            return {
                "id": int(resource_id),
                "title": {"rendered": "Old Product Title"},
                "content": {"rendered": "<p>Old product content</p>"},
                "excerpt": {"rendered": "Old short description"},
            }
        return await super().get_resource(resource_type, resource_id)

    @staticmethod
    def extract_mapping_fields(resource: dict, resource_type: str):
        if resource_type == "product":
            return {
                "cms_type": "wordpress",
                "cms_resource_type": "product",
                "cms_resource_id": str(resource["id"]),
                "cms_resource_slug": str(resource.get("slug") or ""),
                "cms_title": str(resource.get("name") or ""),
                "cms_updated_at": datetime.now(timezone.utc),
                "url": str(resource.get("permalink") or ""),
                "cms_offer": {
                    "source": "woocommerce_rest_readonly",
                    "price": str(resource.get("price") or ""),
                    "regular_price": str(resource.get("regular_price") or ""),
                    "sale_price": str(resource.get("sale_price") or ""),
                    "currency": str(resource.get("currency") or ""),
                    "stock_status": str(resource.get("stock_status") or ""),
                    "availability": "InStock",
                },
                "cms_excerpt": str(resource.get("short_description") or ""),
            }
        return _FakeWordPressClient.extract_mapping_fields(resource, resource_type)


class _FakeWooCategoryWordPressClient(_FakeWooWordPressClient):
    async def test_connection(self):
        return {
            "connected": True,
            "user": "wp-user",
            "capabilities": ["posts", "pages", "products"],
            "companion_installed": True,
            "companion_compatible": True,
            "companion_version": "0.3.0",
            "companion_capabilities": [
                "companion_seo_read",
                "companion_meta_description_write",
                "companion_taxonomy_sync",
                "companion_taxonomy_meta_description_write",
            ],
            "seo_provider": "yoast",
        }

    async def list_product_categories(self, *, page: int = 1, per_page: int = 100):
        if page > 1:
            return [], 1
        return [
            {
                "id": 404,
                "slug": "electromenager",
                "name": "Electromenager",
                "link": "https://example.com/categorie-produit/electromenager/",
            }
        ], 1


class _FakeCompanionWordPressClient(_FakeWordPressClient):
    async def test_connection(self):
        return {
            "connected": True,
            "user": "wp-user",
            "capabilities": ["posts", "pages"],
            "companion_installed": True,
            "companion_compatible": True,
            "companion_version": "0.1.0",
            "companion_capabilities": ["companion_faq_render", "companion_jsonld_render"],
            "companion_error": None,
        }

    async def get_companion_status(self):
        return {
            "companion_installed": True,
            "companion_compatible": True,
            "companion_version": "0.1.0",
            "companion_capabilities": ["companion_faq_render", "companion_jsonld_render"],
            "companion_error": None,
        }


class _FakeAliasedWooWordPressClient(_FakeWooWordPressClient):
    async def list_products(self, *, page: int = 1, per_page: int = 100):
        if page > 1:
            return [], 1
        return [
            {
                "id": 303,
                "slug": "galaxy-s25",
                "name": "Galaxy S25",
                "date_modified_gmt": "2026-02-01T10:20:30Z",
                "permalink": "https://www.example.com/product/galaxy-s25/?utm_source=google&utm_campaign=spring",
            }
        ], 1


class _FakePartialWooWordPressClient(_FakeWooWordPressClient):
    async def list_products(self, *, page: int = 1, per_page: int = 100):
        if page == 1:
            products, _ = await super().list_products(page=page, per_page=per_page)
            return products, 2
        request = httpx.Request("GET", "https://example.com/wp-json/wc/v3/products?page=2")
        response = httpx.Response(500, request=request)
        raise httpx.HTTPStatusError("WooCommerce page failed", request=request, response=response)


class _FakeShopifyClient:
    def __init__(self, *, base_url: str, access_token: str):
        self.base_url = base_url
        self.access_token = access_token

    async def test_connection(self):
        return {"connected": True, "user": "shop-user", "capabilities": ["read_products", "read_pages"]}

    async def list_products(self, *, limit: int = 100, page_info: str | None = None):
        if page_info:
            return [], None
        return [
            {
                "id": 501,
                "handle": "featured-product",
                "title": "Featured Product",
                "updated_at": "2026-02-01T10:20:30Z",
            }
        ], None

    async def list_pages(self, *, limit: int = 100, page_info: str | None = None):
        if page_info:
            return [], None
        return [
            {
                "id": 701,
                "handle": "about-brand",
                "title": "About Brand",
                "updated_at": "2026-02-01T10:20:30Z",
            }
        ], None

    async def get_resource(self, resource_type: str, resource_id: str):
        return {
            "id": int(resource_id),
            "title": "Old Shopify Title",
            "content": "Old Shopify Content",
            "excerpt": "Old Shopify Meta",
            "meta": {"_yoast_wpseo_metadesc": "Old Shopify Meta"},
        }

    async def aclose(self):
        return None

    def extract_mapping_fields(self, resource: dict, resource_type: str):
        handle = str(resource.get("handle") or "")
        url = ""
        if resource_type == "product":
            url = f"{self.base_url}/products/{handle}"
        elif resource_type == "page":
            url = f"{self.base_url}/pages/{handle}"
        return {
            "cms_type": "shopify",
            "cms_resource_type": resource_type,
            "cms_resource_id": str(resource["id"]),
            "cms_resource_slug": handle,
            "cms_title": str(resource.get("title") or ""),
            "cms_updated_at": datetime.now(timezone.utc),
            "url": url,
        }


class _FakePrestaShopClient:
    def __init__(self, *, base_url: str, api_key: str, language_id: str = "", shop_id: str = "", ps_version: str = ""):
        self.base_url = base_url
        self.api_key = api_key
        self.language_id = language_id
        self.shop_id = shop_id
        self.ps_version = ps_version or "8.0.0"

    async def test_connection(self):
        return {
            "connected": True,
            "user": self.base_url,
            "ps_version": self.ps_version,
            "capabilities": ["read_products", "read_cms_pages", "write_products", "write_cms_pages"],
        }

    async def list_products(self, *, page: int = 1, per_page: int = 100):
        if page > 1:
            return []
        return [
            {
                "id": "801",
                "slug": "prestashop-product",
                "title": "Presta Product",
                "updated_at": "2026-02-01T10:20:30Z",
                "url": f"{self.base_url}/801-prestashop-product.html",
            }
        ]

    async def list_pages(self, *, page: int = 1, per_page: int = 100):
        if page > 1:
            return []
        return [
            {
                "id": "901",
                "slug": "about-presta",
                "title": "About Presta",
                "updated_at": "2026-02-01T10:20:30Z",
                "url": f"{self.base_url}/content/901-about-presta",
            }
        ]

    async def get_resource(self, resource_type: str, resource_id: str):
        return {
            "id": resource_id,
            "title": "Old Presta Title",
            "content": "<p>Old Presta Content</p>",
            "excerpt": "Old Presta Meta",
            "meta": {"_yoast_wpseo_metadesc": "Old Presta Meta"},
        }

    async def aclose(self):
        return None

    def extract_mapping_fields(self, resource: dict, resource_type: str):
        return {
            "cms_type": "prestashop",
            "cms_resource_type": resource_type,
            "cms_resource_id": str(resource["id"]),
            "cms_resource_slug": str(resource.get("slug") or ""),
            "cms_title": str(resource.get("title") or ""),
            "cms_updated_at": datetime.now(timezone.utc),
            "url": str(resource.get("url") or ""),
        }


def test_cms_connect_sync_preview_disconnect_flow(client, monkeypatch):
    monkeypatch.setattr("app.services.cms_factory.WordPressClient", _FakeWordPressClient)

    auth = _signup(client, name="CMS User", email="cms_user@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="CMS Project", base_url="https://example.com")

    page_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db = get_db()
    db["pages"].insert_one(
        {
            "_id": ObjectId(page_id),
            "project_id": project_id,
            "url": "https://example.com/blog/post-1",
            "title": "Post 1",
            "html": "<html><body>Post 1</body></html>",
            "created_at": now,
            "updated_at": now,
        }
    )
    db["actions"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://example.com/blog/post-1",
            "type": "UPDATE_TITLE",
            "status": "APPROVED",
            "payload": {"current": "Old Title", "proposed": "Better Title"},
            "created_at": now,
            "updated_at": now,
        }
    )

    connect_res = client.post(
        f"/projects/{project_id}/cms/connect",
        headers=_auth_headers(auth["access_token"]),
        json={
            "cms_type": "wordpress",
            "base_url": "https://example.com",
            "username": "admin",
            "app_password": "app-pass",
        },
    )
    assert connect_res.status_code == 200, connect_res.text
    assert connect_res.json()["status"] == "CONNECTED"

    sync_res = client.post(f"/projects/{project_id}/cms/sync", headers=_auth_headers(auth["access_token"]))
    assert sync_res.status_code == 200, sync_res.text
    assert sync_res.json()["total_wp"] == 2
    assert sync_res.json()["matched"] == 1
    assert sync_res.json()["updated"] == 1
    assert sync_res.json()["unmatched"] == 1

    mappings_res = client.get(f"/projects/{project_id}/cms/mappings", headers=_auth_headers(auth["access_token"]))
    assert mappings_res.status_code == 200, mappings_res.text
    payload = mappings_res.json()
    assert payload["total"] == 1
    assert payload["items"][0]["page_id"] == page_id

    preview_res = client.get(
        f"/projects/{project_id}/cms/preview/{page_id}",
        headers=_auth_headers(auth["access_token"]),
    )
    assert preview_res.status_code == 200, preview_res.text
    preview = preview_res.json()
    assert preview["total_changes"] >= 1
    assert preview["changes"][0]["field"] == "title"
    assert preview["metadata"]["last_sync_at"] is not None
    assert preview["metadata"]["connection_updated_at"] is not None
    assert preview["metadata"]["seo_provider"] in {None, "unknown", "native", "yoast", "rankmath", "seopress", "aioseo"}
    assert preview["metadata"]["stale_sync"] is False
    assert preview["metadata"]["stale_provider"] is False

    disconnect_res = client.delete(f"/projects/{project_id}/cms/disconnect", headers=_auth_headers(auth["access_token"]))
    assert disconnect_res.status_code == 200, disconnect_res.text
    assert disconnect_res.json()["status"] == "DISCONNECTED"

    status_res = client.get(f"/projects/{project_id}/cms/status", headers=_auth_headers(auth["access_token"]))
    assert status_res.status_code == 200, status_res.text
    assert status_res.json()["status"] == "DISCONNECTED"
    assert "updated_at" in status_res.json()

    mapping_doc = db["cms_page_mappings"].find_one({"project_id": project_id, "page_id": page_id})
    assert mapping_doc is not None
    assert mapping_doc["sync_status"] == "STALE"


def test_cms_connect_rejects_loopback_base_url_even_in_dev(client):
    auth = _signup(client, name="CMS SSRF", email="cms_ssrf@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="CMS SSRF Project", base_url="https://example.com")

    connect_res = client.post(
        f"/projects/{project_id}/cms/connect",
        headers=_auth_headers(auth["access_token"]),
        json={
            "cms_type": "wordpress",
            "base_url": "http://127.0.0.1:8080",
            "username": "admin",
            "app_password": "app-pass",
        },
    )
    assert connect_res.status_code == 422, connect_res.text


def test_cms_connect_rejects_site_that_does_not_match_selected_project(client, monkeypatch):
    monkeypatch.setattr("app.services.cms_factory.WordPressClient", _FakeWordPressClient)

    auth = _signup(client, name="CMS Mismatch", email="cms_mismatch@example.com", password="password123")
    project_id = _create_project(
        client,
        token=auth["access_token"],
        name="Electro MBH",
        base_url="https://electro-mbh.tn",
    )

    connect_res = client.post(
        f"/projects/{project_id}/cms/connect",
        headers=_auth_headers(auth["access_token"]),
        json={
            "cms_type": "wordpress",
            "base_url": "https://tdiscount.tn",
            "username": "admin",
            "app_password": "app-pass",
        },
    )
    assert connect_res.status_code == 422, connect_res.text
    assert "selected project is electro-mbh.tn" in connect_res.json()["detail"]
    assert "CMS URL is tdiscount.tn" in connect_res.json()["detail"]


def test_cms_status_is_multi_tenant_isolated(client):
    auth_a = _signup(client, name="CMS A", email="cms_a@example.com", password="password123")
    auth_b = _signup(client, name="CMS B", email="cms_b@example.com", password="password123")
    project_b = _create_project(client, token=auth_b["access_token"], name="CMS B Project", base_url="https://example.org")

    status_res = client.get(f"/projects/{project_b}/cms/status", headers=_auth_headers(auth_a["access_token"]))
    assert status_res.status_code == 403, status_res.text


def test_cms_connect_supports_wordpress_dot_com(client, monkeypatch):
    monkeypatch.setattr("app.services.cms_factory.WordPressComClient", _FakeWordPressClient)

    auth = _signup(client, name="CMS WPcom", email="cms_wpcom@example.com", password="password123")
    project_id = _create_project(
        client,
        token=auth["access_token"],
        name="CMS WPcom Project",
        base_url="https://example.com",
    )

    connect_res = client.post(
        f"/projects/{project_id}/cms/connect",
        headers=_auth_headers(auth["access_token"]),
        json={
            "cms_type": "wordpress",
            "base_url": "https://mysite.wordpress.com",
            "username": "admin",
            "app_password": "app-pass",
        },
    )
    assert connect_res.status_code == 200, connect_res.text
    assert connect_res.json()["status"] == "CONNECTED"


def test_cms_connect_and_refresh_exposes_wordpress_companion(client, monkeypatch):
    monkeypatch.setattr("app.services.cms_factory.WordPressClient", _FakeCompanionWordPressClient)

    auth = _signup(client, name="CMS Companion", email="cms_companion@example.com", password="password123")
    project_id = _create_project(
        client,
        token=auth["access_token"],
        name="CMS Companion Project",
        base_url="https://example.com",
    )

    connect_res = client.post(
        f"/projects/{project_id}/cms/connect",
        headers=_auth_headers(auth["access_token"]),
        json={
            "cms_type": "wordpress",
            "base_url": "https://example.com",
            "username": "admin",
            "app_password": "app-pass",
        },
    )
    assert connect_res.status_code == 200, connect_res.text
    assert connect_res.json()["companion_installed"] is True
    assert connect_res.json()["companion_compatible"] is True
    assert connect_res.json()["companion_version"] == "0.1.0"

    refresh_res = client.post(
        f"/projects/{project_id}/cms/companion/refresh",
        headers=_auth_headers(auth["access_token"]),
    )
    assert refresh_res.status_code == 200, refresh_res.text
    assert refresh_res.json()["companion_installed"] is True
    assert "companion_faq_render" in refresh_res.json()["companion_capabilities"]

    download_res = client.get(
        f"/projects/{project_id}/cms/companion/download",
        headers=_auth_headers(auth["access_token"]),
    )
    assert download_res.status_code == 200, download_res.text
    assert download_res.headers["content-type"].startswith("application/zip")
    with zipfile.ZipFile(BytesIO(download_res.content)) as archive:
        names = archive.namelist()
    assert "smartgeo-companion/smartgeo-companion.php" in names
    assert "wordpress-companion/smartgeo-companion.php" not in names


def test_cms_connect_sync_preview_wordpress_woocommerce_products_flow(client, monkeypatch):
    monkeypatch.setattr("app.services.cms_factory.WordPressClient", _FakeWooWordPressClient)

    auth = _signup(client, name="CMS Woo", email="cms_woo@example.com", password="password123")
    project_id = _create_project(
        client,
        token=auth["access_token"],
        name="CMS Woo Project",
        base_url="https://example.com",
    )

    page_id = str(ObjectId())
    post_page_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db = get_db()
    db["pages"].insert_one(
        {
            "_id": ObjectId(page_id),
            "project_id": project_id,
            "url": "https://example.com/product/galaxy-s25",
            "title": "Galaxy S25",
            "html": "<html><body>Galaxy S25</body></html>",
            "created_at": now,
            "updated_at": now,
        }
    )
    db["pages"].insert_one(
        {
            "_id": ObjectId(post_page_id),
            "project_id": project_id,
            "url": "https://example.com/blog/post-1",
            "title": "Post 1",
            "html": "<html><body>Post 1</body></html>",
            "created_at": now,
            "updated_at": now,
        }
    )
    db["actions"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://example.com/product/galaxy-s25",
            "type": "UPDATE_TITLE",
            "status": "APPROVED",
            "payload": {"current": "Old Product Title", "proposed": "Better Product Title"},
            "created_at": now,
            "updated_at": now,
        }
    )

    connect_res = client.post(
        f"/projects/{project_id}/cms/connect",
        headers=_auth_headers(auth["access_token"]),
        json={
            "cms_type": "wordpress",
            "base_url": "https://example.com",
            "username": "admin",
            "app_password": "app-pass",
        },
    )
    assert connect_res.status_code == 200, connect_res.text
    assert connect_res.json()["status"] == "CONNECTED"
    assert "products" in connect_res.json()["capabilities"]

    sync_res = client.post(f"/projects/{project_id}/cms/sync", headers=_auth_headers(auth["access_token"]))
    assert sync_res.status_code == 200, sync_res.text
    assert sync_res.json()["total_wp"] == 3
    assert sync_res.json()["matched"] == 2
    assert sync_res.json()["updated"] == 2
    assert sync_res.json()["unmatched"] == 1

    mappings_res = client.get(f"/projects/{project_id}/cms/mappings", headers=_auth_headers(auth["access_token"]))
    assert mappings_res.status_code == 200, mappings_res.text
    payload = mappings_res.json()
    assert payload["total"] == 2
    product_mapping = next(item for item in payload["items"] if item["page_id"] == page_id)
    assert product_mapping["cms_resource_type"] == "product"
    assert product_mapping["cms_offer"]["price"] == "1299.900"
    assert product_mapping["cms_offer"]["currency"] == "TND"

    features = db["page_features"].find_one({"project_id": project_id, "page_id": page_id})
    assert features["price_value"] == "1299.900"
    assert features["price_currency"] == "TND"
    assert features["availability"] == "InStock"
    assert features["cms_visible_description"] == "Smartphone Android avec ecran AMOLED et format compact."
    assert features["fact_bank"]["facts"]["price"]["value"] == "1299.900"
    assert features["fact_bank"]["facts"]["price_currency"]["value"] == "TND"

    preview_res = client.get(
        f"/projects/{project_id}/cms/preview/{page_id}",
        headers=_auth_headers(auth["access_token"]),
    )
    assert preview_res.status_code == 200, preview_res.text
    preview = preview_res.json()
    assert preview["total_changes"] >= 1
    assert preview["changes"][0]["field"] == "title"


def test_cms_sync_matches_woocommerce_product_categories_when_companion_exposes_terms(client, monkeypatch):
    monkeypatch.setattr("app.services.cms_factory.WordPressClient", _FakeWooCategoryWordPressClient)

    auth = _signup(client, name="CMS Woo Category", email="cms_woo_category@example.com", password="password123")
    project_id = _create_project(
        client,
        token=auth["access_token"],
        name="CMS Woo Category Project",
        base_url="https://example.com",
    )

    page_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db = get_db()
    db["pages"].insert_one(
        {
            "_id": ObjectId(page_id),
            "project_id": project_id,
            "url": "https://example.com/categorie-produit/electromenager",
            "title": "Electromenager",
            "html": "<html><body>Electromenager</body></html>",
            "created_at": now,
            "updated_at": now,
        }
    )

    connect_res = client.post(
        f"/projects/{project_id}/cms/connect",
        headers=_auth_headers(auth["access_token"]),
        json={
            "cms_type": "wordpress",
            "base_url": "https://example.com",
            "username": "admin",
            "app_password": "app-pass",
        },
    )
    assert connect_res.status_code == 200, connect_res.text
    assert "product_categories" not in connect_res.json()["capabilities"]
    assert "companion_taxonomy_sync" in connect_res.json()["companion_capabilities"]

    sync_res = client.post(f"/projects/{project_id}/cms/sync", headers=_auth_headers(auth["access_token"]))
    assert sync_res.status_code == 200, sync_res.text
    assert sync_res.json()["matched"] >= 1

    mapping_doc = db["cms_page_mappings"].find_one({"project_id": project_id, "page_id": page_id})
    assert mapping_doc is not None
    assert mapping_doc["cms_resource_type"] == "product_cat"
    assert mapping_doc["cms_resource_id"] == "404"


def test_cms_sync_matches_urls_with_or_without_trailing_slash(client, monkeypatch):
    monkeypatch.setattr("app.services.cms_factory.WordPressClient", _FakeWooWordPressClient)

    auth = _signup(client, name="CMS Slash", email="cms_slash@example.com", password="password123")
    project_id = _create_project(
        client,
        token=auth["access_token"],
        name="CMS Slash Project",
        base_url="https://example.com",
    )

    page_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db = get_db()
    db["pages"].insert_one(
        {
            "_id": ObjectId(page_id),
            "project_id": project_id,
            "url": "https://example.com/product/galaxy-s25/",
            "title": "Galaxy S25",
            "html": "<html><body>Galaxy S25</body></html>",
            "created_at": now,
            "updated_at": now,
        }
    )

    connect_res = client.post(
        f"/projects/{project_id}/cms/connect",
        headers=_auth_headers(auth["access_token"]),
        json={
            "cms_type": "wordpress",
            "base_url": "https://example.com",
            "username": "admin",
            "app_password": "app-pass",
        },
    )
    assert connect_res.status_code == 200, connect_res.text

    db["pages"].update_one({"_id": ObjectId(page_id)}, {"$set": {"url": "https://example.com/product/galaxy-s25"}})

    sync_res = client.post(f"/projects/{project_id}/cms/sync", headers=_auth_headers(auth["access_token"]))
    assert sync_res.status_code == 200, sync_res.text
    assert sync_res.json()["matched"] == 1
    assert sync_res.json()["updated"] == 1

    mappings_res = client.get(f"/projects/{project_id}/cms/mappings", headers=_auth_headers(auth["access_token"]))
    assert mappings_res.status_code == 200, mappings_res.text
    payload = mappings_res.json()
    assert payload["total"] == 1
    assert payload["items"][0]["page_id"] == page_id
    assert payload["items"][0]["cms_resource_type"] == "product"


def test_cms_sync_matches_www_and_utm_variants_safely(client, monkeypatch):
    monkeypatch.setattr("app.services.cms_factory.WordPressClient", _FakeAliasedWooWordPressClient)

    auth = _signup(client, name="CMS Alias", email="cms_alias@example.com", password="password123")
    project_id = _create_project(
        client,
        token=auth["access_token"],
        name="CMS Alias Project",
        base_url="https://example.com",
    )

    page_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db = get_db()
    db["pages"].insert_one(
        {
            "_id": ObjectId(page_id),
            "project_id": project_id,
            "url": "https://example.com/product/galaxy-s25",
            "title": "Galaxy S25",
            "html": "<html><body>Galaxy S25</body></html>",
            "created_at": now,
            "updated_at": now,
        }
    )

    connect_res = client.post(
        f"/projects/{project_id}/cms/connect",
        headers=_auth_headers(auth["access_token"]),
        json={
            "cms_type": "wordpress",
            "base_url": "https://www.example.com",
            "username": "admin",
            "app_password": "app-pass",
        },
    )
    assert connect_res.status_code == 200, connect_res.text

    sync_res = client.post(f"/projects/{project_id}/cms/sync", headers=_auth_headers(auth["access_token"]))
    assert sync_res.status_code == 200, sync_res.text
    assert sync_res.json()["matched"] == 1
    assert sync_res.json()["updated"] == 1

    mappings_res = client.get(f"/projects/{project_id}/cms/mappings", headers=_auth_headers(auth["access_token"]))
    assert mappings_res.status_code == 200, mappings_res.text
    payload = mappings_res.json()
    assert payload["total"] == 1
    assert payload["items"][0]["page_id"] == page_id
    assert payload["items"][0]["cms_resource_type"] == "product"


def test_cms_sync_keeps_partial_woocommerce_results_when_later_product_page_fails(client, monkeypatch):
    monkeypatch.setattr("app.services.cms_factory.WordPressClient", _FakePartialWooWordPressClient)

    auth = _signup(client, name="CMS Partial", email="cms_partial@example.com", password="password123")
    project_id = _create_project(
        client,
        token=auth["access_token"],
        name="CMS Partial Project",
        base_url="https://example.com",
    )

    page_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db = get_db()
    db["pages"].insert_one(
        {
            "_id": ObjectId(page_id),
            "project_id": project_id,
            "url": "https://example.com/product/galaxy-s25",
            "title": "Galaxy S25",
            "html": "<html><body>Galaxy S25</body></html>",
            "created_at": now,
            "updated_at": now,
        }
    )

    connect_res = client.post(
        f"/projects/{project_id}/cms/connect",
        headers=_auth_headers(auth["access_token"]),
        json={
            "cms_type": "wordpress",
            "base_url": "https://example.com",
            "username": "admin",
            "app_password": "app-pass",
        },
    )
    assert connect_res.status_code == 200, connect_res.text

    sync_res = client.post(f"/projects/{project_id}/cms/sync", headers=_auth_headers(auth["access_token"]))
    assert sync_res.status_code == 200, sync_res.text
    payload = sync_res.json()
    assert payload["matched"] == 1
    assert payload["updated"] == 1
    assert payload["warnings"] == [
        "WordPress could not return one product batch during sync. "
        "The rest of the site was still checked, but that batch will need another sync attempt later."
    ]

    status_res = client.get(f"/projects/{project_id}/cms/status", headers=_auth_headers(auth["access_token"]))
    assert status_res.status_code == 200, status_res.text
    assert status_res.json()["status"] == "CONNECTED"
    assert status_res.json()["sync_error"] is None


def test_cms_connect_sync_preview_shopify_flow(client, monkeypatch):
    monkeypatch.setattr("app.services.cms_factory.ShopifyClient", _FakeShopifyClient)

    auth = _signup(client, name="CMS Shopify", email="cms_shopify@example.com", password="password123")
    project_id = _create_project(
        client,
        token=auth["access_token"],
        name="CMS Shopify Project",
        base_url="https://store.example.com",
    )

    page_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db = get_db()
    db["pages"].insert_one(
        {
            "_id": ObjectId(page_id),
            "project_id": project_id,
            "url": "https://store.example.com/products/featured-product",
            "title": "Featured Product",
            "html": "<html><body>Featured Product</body></html>",
            "created_at": now,
            "updated_at": now,
        }
    )
    db["actions"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://store.example.com/products/featured-product",
            "type": "UPDATE_TITLE",
            "status": "APPROVED",
            "payload": {"current": "Old Shopify Title", "proposed": "Better Shopify Title"},
            "created_at": now,
            "updated_at": now,
        }
    )

    connect_res = client.post(
        f"/projects/{project_id}/cms/connect",
        headers=_auth_headers(auth["access_token"]),
        json={
            "cms_type": "shopify",
            "base_url": "https://store.example.com",
            "access_token": "shpat_test_token",
        },
    )
    assert connect_res.status_code == 200, connect_res.text
    assert connect_res.json()["status"] == "CONNECTED"
    assert connect_res.json()["cms_type"] == "shopify"

    sync_res = client.post(f"/projects/{project_id}/cms/sync", headers=_auth_headers(auth["access_token"]))
    assert sync_res.status_code == 200, sync_res.text
    assert sync_res.json()["total_wp"] == 2
    assert sync_res.json()["matched"] == 1
    assert sync_res.json()["updated"] == 1
    assert sync_res.json()["unmatched"] == 1

    mappings_res = client.get(f"/projects/{project_id}/cms/mappings", headers=_auth_headers(auth["access_token"]))
    assert mappings_res.status_code == 200, mappings_res.text
    payload = mappings_res.json()
    assert payload["total"] == 1
    assert payload["items"][0]["page_id"] == page_id
    assert payload["items"][0]["cms_type"] == "shopify"
    assert payload["items"][0]["cms_resource_type"] == "product"

    preview_res = client.get(
        f"/projects/{project_id}/cms/preview/{page_id}",
        headers=_auth_headers(auth["access_token"]),
    )
    assert preview_res.status_code == 200, preview_res.text
    preview = preview_res.json()
    assert preview["total_changes"] >= 1
    assert preview["changes"][0]["field"] == "title"


def test_cms_connect_sync_preview_prestashop_flow(client, monkeypatch):
    monkeypatch.setattr("app.services.cms_factory.PrestaShopClient", _FakePrestaShopClient)

    auth = _signup(client, name="CMS Presta", email="cms_presta@example.com", password="password123")
    project_id = _create_project(
        client,
        token=auth["access_token"],
        name="CMS Presta Project",
        base_url="https://shop.example.com",
    )

    page_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db = get_db()
    db["pages"].insert_one(
        {
            "_id": ObjectId(page_id),
            "project_id": project_id,
            "url": "https://shop.example.com/801-prestashop-product.html",
            "title": "Presta Product",
            "html": "<html><body>Presta Product</body></html>",
            "created_at": now,
            "updated_at": now,
        }
    )
    db["actions"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://shop.example.com/801-prestashop-product.html",
            "type": "UPDATE_META_DESCRIPTION",
            "status": "APPROVED",
            "payload": {"current": "Old Presta Meta", "proposed": "Better Presta Meta"},
            "created_at": now,
            "updated_at": now,
        }
    )

    connect_res = client.post(
        f"/projects/{project_id}/cms/connect",
        headers=_auth_headers(auth["access_token"]),
        json={
            "cms_type": "prestashop",
            "base_url": "https://shop.example.com",
            "api_key": "prestashop-key",
            "language_id": 1,
            "shop_id": 1,
        },
    )
    assert connect_res.status_code == 200, connect_res.text
    assert connect_res.json()["status"] == "CONNECTED"
    assert connect_res.json()["cms_type"] == "prestashop"

    sync_res = client.post(f"/projects/{project_id}/cms/sync", headers=_auth_headers(auth["access_token"]))
    assert sync_res.status_code == 200, sync_res.text
    assert sync_res.json()["total_wp"] == 2
    assert sync_res.json()["matched"] == 1
    assert sync_res.json()["updated"] == 1
    assert sync_res.json()["unmatched"] == 1

    mappings_res = client.get(f"/projects/{project_id}/cms/mappings", headers=_auth_headers(auth["access_token"]))
    assert mappings_res.status_code == 200, mappings_res.text
    payload = mappings_res.json()
    assert payload["total"] == 1
    assert payload["items"][0]["page_id"] == page_id
    assert payload["items"][0]["cms_type"] == "prestashop"
    assert payload["items"][0]["cms_resource_type"] == "product"

    preview_res = client.get(
        f"/projects/{project_id}/cms/preview/{page_id}",
        headers=_auth_headers(auth["access_token"]),
    )
    assert preview_res.status_code == 200, preview_res.text
    preview = preview_res.json()
    assert preview["total_changes"] >= 1
    assert preview["changes"][0]["field"] == "meta_description"

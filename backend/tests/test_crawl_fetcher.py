from __future__ import annotations

from app.services.crawl_fetcher import parse_sitemap_xml


def test_parse_sitemap_urlset():
    xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://example.com/a</loc></url>
      <url><loc>https://example.com/b</loc></url>
    </urlset>
    """
    urls, nested = parse_sitemap_xml(xml)
    assert urls == ["https://example.com/a", "https://example.com/b"]
    assert nested == []


def test_parse_sitemap_index():
    xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://example.com/sitemap-products.xml</loc></sitemap>
    </sitemapindex>
    """
    urls, nested = parse_sitemap_xml(xml)
    assert urls == []
    assert nested == ["https://example.com/sitemap-products.xml"]

import pytest
from app.services.crawl_fetcher import CrawlFetcher
from app.services.browser_profiles import BrowserProfile

@pytest.mark.anyio
async def test_crawl_fetcher_init_mobile(monkeypatch):
    # Ensure no static UA override blocks this test
    monkeypatch.setattr("app.services.crawl_fetcher._STATIC_USER_AGENT", None)
    
    fetcher = CrawlFetcher(mobile=True)
    assert fetcher._profile.sec_ch_ua_mobile == "?1"
    name_lower = fetcher._profile.name.lower()
    assert "android" in name_lower or "mobile" in name_lower

@pytest.mark.anyio
async def test_crawl_fetcher_init_desktop(monkeypatch):
    # Ensure no static UA override blocks this test
    monkeypatch.setattr("app.services.crawl_fetcher._STATIC_USER_AGENT", None)

    fetcher = CrawlFetcher(mobile=False)
    assert fetcher._profile.sec_ch_ua_mobile == "?0"

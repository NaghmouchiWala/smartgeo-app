from app.services.sentry import init_sentry


def test_sentry_is_disabled_under_pytest_by_default(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "https://example.invalid/1")
    monkeypatch.delenv("SENTRY_ENABLE_IN_TESTS", raising=False)

    assert init_sentry() is False

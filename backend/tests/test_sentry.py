from app.services.sentry import _before_send_log, init_sentry


def test_sentry_is_disabled_under_pytest_by_default(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "https://example.invalid/1")
    monkeypatch.delenv("SENTRY_ENABLE_IN_TESTS", raising=False)

    assert init_sentry() is False


def test_sentry_log_scrubber_removes_sensitive_attributes(monkeypatch):
    monkeypatch.setenv("SENTRY_ENVIRONMENT", "production")

    log = {
        "severity_text": "info",
        "attributes": {
            "project_id": "project-1",
            "authorization": "Bearer secret",
            "api_key": "secret",
            "password_hint": "secret",
        },
    }

    scrubbed = _before_send_log(log, {})

    assert scrubbed is log
    assert scrubbed["attributes"] == {"project_id": "project-1"}


def test_sentry_log_scrubber_drops_debug_logs_in_prod(monkeypatch):
    monkeypatch.setenv("SENTRY_ENVIRONMENT", "production")

    assert _before_send_log({"severity_text": "debug", "attributes": {}}, {}) is None

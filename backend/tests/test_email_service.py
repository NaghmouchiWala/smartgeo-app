from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services import email_service


@pytest.mark.anyio
async def test_send_verification_code_falls_back_cleanly_without_api_key(monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    sent = await email_service.send_verification_code("user@example.com", "123456", "User")
    assert sent is True


@pytest.mark.anyio
async def test_send_password_reset_code_posts_to_resend(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    monkeypatch.setenv("EMAIL_FROM", "onboarding@resend.dev")
    post_mock = AsyncMock()
    post_mock.return_value.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient.post", post_mock):
        sent = await email_service.send_password_reset_code("reset@example.com", "654321", "Reset User")

    assert sent is True
    assert post_mock.await_count == 1
    _, kwargs = post_mock.await_args
    assert kwargs["json"]["to"] == ["reset@example.com"]
    assert kwargs["json"]["subject"] == "Reset your SmartGEO password"
    assert "654321" in kwargs["json"]["html"]

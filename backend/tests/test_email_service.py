from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from app.services import email_service


@pytest.mark.anyio
async def test_send_verification_code_falls_back_cleanly_without_api_key(monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)
    sent = await email_service.send_verification_code("user@example.com", "123456", "User")
    assert sent is True


@pytest.mark.anyio
async def test_send_verification_code_uses_smtp_first(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "465")
    monkeypatch.setenv("SMTP_SECURE", "true")
    monkeypatch.setenv("SMTP_USER", "sender@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    monkeypatch.setenv("EMAIL_FROM", "SmartGEO <sender@example.com>")

    smtp_instance = MagicMock()
    smtp_context = MagicMock()
    smtp_context.__enter__.return_value = smtp_instance
    smtp_context.__exit__.return_value = None

    with patch("smtplib.SMTP_SSL", return_value=smtp_context) as smtp_ssl:
        sent = await email_service.send_verification_code("user@example.com", "123456", "<script>alert(1)</script>")

    assert sent is True
    smtp_ssl.assert_called_once_with("smtp.example.com", 465, timeout=10)
    smtp_instance.login.assert_called_once_with("sender@example.com", "secret")
    assert smtp_instance.send_message.call_count == 1
    sent_message = smtp_instance.send_message.call_args.args[0]
    html_part = sent_message.get_payload()[1].get_content()
    assert "&lt;script&gt;" in html_part
    assert "<script>" not in html_part


@pytest.mark.anyio
async def test_send_password_reset_code_uses_smtp(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_SECURE", "false")
    monkeypatch.setenv("SMTP_USER", "sender@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    monkeypatch.setenv("EMAIL_FROM", "SmartGEO <sender@example.com>")

    smtp_instance = MagicMock()
    smtp_context = MagicMock()
    smtp_context.__enter__.return_value = smtp_instance
    smtp_context.__exit__.return_value = None

    with patch("smtplib.SMTP", return_value=smtp_context) as smtp:
        sent = await email_service.send_password_reset_code("reset@example.com", "654321", "Reset User")

    assert sent is True
    smtp.assert_called_once_with("smtp.example.com", 587, timeout=10)
    smtp_instance.starttls.assert_called_once()
    smtp_instance.login.assert_called_once_with("sender@example.com", "secret")
    assert smtp_instance.send_message.call_count == 1

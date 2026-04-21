from __future__ import annotations

import os
from typing import Final

import httpx

from app.services.env import is_prod_env
from app.services.utils import get_logger


logger = get_logger(__name__)

RESEND_API_URL = "https://api.resend.com/emails"
DEFAULT_FROM_EMAIL = "onboarding@resend.dev"
DEFAULT_APP_NAME = "SmartGEO"
_RESEND_SANDBOX_HINT: Final[str] = "You can only send testing emails to your own email address"


def _get_resend_api_key() -> str | None:
    return os.getenv("RESEND_API_KEY")


def _get_from_email() -> str:
    return os.getenv("EMAIL_FROM", DEFAULT_FROM_EMAIL)


def _get_app_name() -> str:
    return os.getenv("APP_NAME", DEFAULT_APP_NAME)


async def _send_email(*, to_email: str, subject: str, html: str) -> bool:
    api_key = _get_resend_api_key()
    if not api_key:
        logger.warning("RESEND_API_KEY not configured; skipping live email delivery to %s", to_email)
        return True

    payload = {
        "from": f"{_get_app_name()} <{_get_from_email()}>",
        "to": [to_email],
        "subject": subject,
        "html": html,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(RESEND_API_URL, json=payload, headers=headers)
            response.raise_for_status()
        return True
    except httpx.HTTPStatusError as exc:
        response_text = exc.response.text
        if exc.response.status_code == 403 and _RESEND_SANDBOX_HINT in response_text:
            logger.error(
                "Resend sandbox blocked email delivery to %s. Verify a sending domain and change EMAIL_FROM to that domain, or use the Resend account owner's email while testing. Response: %s",
                to_email,
                response_text,
            )
        else:
            logger.error(
                "Email delivery failed for %s with Resend status %s: %s",
                to_email,
                exc.response.status_code,
                response_text,
            )
        return False
    except Exception as exc:  # noqa: BLE001
        logger.error("Email delivery failed for %s: %s", to_email, exc)
        return False


async def send_verification_code(to_email: str, code: str, name: str) -> bool:
    if not _get_resend_api_key():
        logger.warning("Verification code for %s: %s", to_email, code)

    subject = f"{code} is your {_get_app_name()} verification code"
    html = f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 24px;">
      <h2 style="margin-bottom: 12px;">Verify your email address</h2>
      <p>Hi {name},</p>
      <p>Use the code below to verify your email address and continue setting up {_get_app_name()}.</p>
      <div style="background: #f4f4f5; padding: 18px; border-radius: 10px; text-align: center; margin: 24px 0;">
        <div style="font-size: 34px; font-weight: 700; letter-spacing: 6px; color: #09090b;">{code}</div>
      </div>
      <p>This code expires in 10 minutes.</p>
      <p>If you did not create this account, you can ignore this email.</p>
    </div>
    """
    delivered = await _send_email(to_email=to_email, subject=subject, html=html)
    if not delivered and not is_prod_env():
        logger.warning("Email delivery fallback for %s. Verification code: %s", to_email, code)
    return delivered


async def send_password_reset_code(to_email: str, code: str, name: str) -> bool:
    if not _get_resend_api_key():
        logger.warning("Password reset code for %s: %s", to_email, code)

    subject = f"Reset your {_get_app_name()} password"
    html = f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 24px;">
      <h2 style="margin-bottom: 12px;">Password reset request</h2>
      <p>Hi {name},</p>
      <p>Use the code below to reset your {_get_app_name()} password.</p>
      <div style="background: #f4f4f5; padding: 18px; border-radius: 10px; text-align: center; margin: 24px 0;">
        <div style="font-size: 34px; font-weight: 700; letter-spacing: 6px; color: #09090b;">{code}</div>
      </div>
      <p>This code expires in 10 minutes.</p>
      <p>If you did not request a password reset, you can ignore this email.</p>
    </div>
    """
    delivered = await _send_email(to_email=to_email, subject=subject, html=html)
    if not delivered and not is_prod_env():
        logger.warning("Email delivery fallback for %s. Password reset code: %s", to_email, code)
    return delivered

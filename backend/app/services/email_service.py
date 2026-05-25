from __future__ import annotations

import os
import smtplib
from asyncio import to_thread
from email.message import EmailMessage
from email.utils import parseaddr
from html import escape

from app.services.env import is_prod_env
from app.services.utils import get_logger


logger = get_logger(__name__)

DEFAULT_APP_NAME = "SmartGEO"
DEFAULT_FROM_EMAIL = "SmartGEO <smartgeo@galylio.com>"


def _get_from_email() -> str:
    return os.getenv("EMAIL_FROM", DEFAULT_FROM_EMAIL)


def _get_app_name() -> str:
    return os.getenv("APP_NAME", DEFAULT_APP_NAME)


def _smtp_config() -> dict[str, object] | None:
    host = os.getenv("SMTP_HOST", "").strip()
    username = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    if not host or not username or not password:
        return None

    try:
        port = int(os.getenv("SMTP_PORT", "465"))
    except ValueError:
        logger.warning("Invalid SMTP_PORT=%r, using 465", os.getenv("SMTP_PORT"))
        port = 465

    secure = os.getenv("SMTP_SECURE", "true").strip().lower() not in {"0", "false", "no", "off"}
    return {
        "host": host,
        "port": port,
        "secure": secure,
        "username": username,
        "password": password,
    }


def _from_address() -> str:
    configured = _get_from_email()
    _, parsed_address = parseaddr(configured)
    return parsed_address or configured


def mask_email_for_logs(value: str) -> str:
    local, sep, domain = value.partition("@")
    if not sep:
        return "unknown"
    visible = local[:2] if len(local) > 2 else local[:1]
    return f"{visible}***@{domain}"


def _send_email_with_smtp(*, to_email: str, subject: str, html: str) -> bool:
    config = _smtp_config()
    if not config:
        return False

    text = " ".join(html.replace("<br>", "\n").split())
    message = EmailMessage()
    message["From"] = _get_from_email()
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(text)
    message.add_alternative(html, subtype="html")

    try:
        if bool(config["secure"]):
            with smtplib.SMTP_SSL(str(config["host"]), int(config["port"]), timeout=10) as smtp:
                smtp.login(str(config["username"]), str(config["password"]))
                smtp.send_message(message, from_addr=_from_address(), to_addrs=[to_email])
        else:
            with smtplib.SMTP(str(config["host"]), int(config["port"]), timeout=10) as smtp:
                smtp.starttls()
                smtp.login(str(config["username"]), str(config["password"]))
                smtp.send_message(message, from_addr=_from_address(), to_addrs=[to_email])
        return True
    except Exception as exc:  # noqa: BLE001
        logger.error("SMTP email delivery failed for %s: %s", mask_email_for_logs(to_email), exc)
        return False


async def _send_email(*, to_email: str, subject: str, html: str) -> bool:
    smtp_sent = await to_thread(_send_email_with_smtp, to_email=to_email, subject=subject, html=html)
    if smtp_sent:
        return True

    if not is_prod_env():
        logger.warning("Email provider not configured or delivery failed; using development log fallback for %s", mask_email_for_logs(to_email))
        return True

    logger.error("No email provider could deliver auth email to %s", mask_email_for_logs(to_email))
    return False


async def send_verification_code(to_email: str, code: str, name: str) -> bool:
    subject = f"{code} is your {_get_app_name()} verification code"
    display_name = escape(name or "there")
    app_name = escape(_get_app_name())
    html = f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 24px;">
      <h2 style="margin-bottom: 12px;">Verify your email address</h2>
      <p>Hi {display_name},</p>
      <p>Use the code below to verify your email address and continue setting up {app_name}.</p>
      <div style="background: #f4f4f5; padding: 18px; border-radius: 10px; text-align: center; margin: 24px 0;">
        <div style="font-size: 34px; font-weight: 700; letter-spacing: 6px; color: #09090b;">{code}</div>
      </div>
      <p>This code expires in 10 minutes.</p>
      <p>If you did not create this account, you can ignore this email.</p>
    </div>
    """
    delivered = await _send_email(to_email=to_email, subject=subject, html=html)
    if not delivered and not is_prod_env():
        logger.warning("Email delivery fallback triggered for %s. Verification code omitted from logs.", mask_email_for_logs(to_email))
    return delivered


async def send_password_reset_code(to_email: str, code: str, name: str) -> bool:
    subject = f"Reset your {_get_app_name()} password"
    display_name = escape(name or "there")
    app_name = escape(_get_app_name())
    html = f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 24px;">
      <h2 style="margin-bottom: 12px;">Password reset request</h2>
      <p>Hi {display_name},</p>
      <p>Use the code below to reset your {app_name} password.</p>
      <div style="background: #f4f4f5; padding: 18px; border-radius: 10px; text-align: center; margin: 24px 0;">
        <div style="font-size: 34px; font-weight: 700; letter-spacing: 6px; color: #09090b;">{code}</div>
      </div>
      <p>This code expires in 10 minutes.</p>
      <p>If you did not request a password reset, you can ignore this email.</p>
    </div>
    """
    delivered = await _send_email(to_email=to_email, subject=subject, html=html)
    if not delivered and not is_prod_env():
        logger.warning("Email delivery fallback triggered for %s. Password reset code omitted from logs.", mask_email_for_logs(to_email))
    return delivered

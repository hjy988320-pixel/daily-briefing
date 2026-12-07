"""Zero-dependency multi-provider SMTP SSL + Resend API email delivery module."""

from __future__ import annotations

import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

import requests

SMTP_PROVIDERS: dict[str, tuple[str, int]] = {
    "qq.com": ("smtp.qq.com", 465),
    "foxmail.com": ("smtp.qq.com", 465),
    "163.com": ("smtp.163.com", 465),
    "126.com": ("smtp.126.com", 465),
    "gmail.com": ("smtp.gmail.com", 465),
}


def resolve_smtp_host_port(sender_email: str) -> tuple[str, int]:
    """Select SMTP_SSL host and port based on the sender email domain."""
    domain = sender_email.strip().lower().rsplit("@", 1)[-1]
    return SMTP_PROVIDERS.get(domain, ("smtp.gmail.com", 465))


def send_gmail_html(
    subject: str,
    html_body: str,
    plain_fallback: str,
    gmail_user: str,
    gmail_app_password: str,
    recipient: str | None = None,
) -> None:
    """Send a UTF-8 HTML email with plain-text fallback over SMTP_SSL (port 465)."""
    sender = gmail_user.strip()
    target_email = (recipient or sender).strip()
    cleaned_password = gmail_app_password.replace(" ", "").strip()
    smtp_host, smtp_port = resolve_smtp_host_port(sender)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = formataddr(("每日专属日报", sender))
    msg["To"] = target_email

    msg.attach(MIMEText(plain_fallback, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30) as server:
        server.login(sender, cleaned_password)
        server.sendmail(sender, [target_email], msg.as_string())


def send_resend_html(
    subject: str,
    html_body: str,
    plain_fallback: str,
    resend_api_key: str,
    recipient: str,
) -> None:
    """Send a UTF-8 HTML email via Resend HTTPS API (no Google 2SV required)."""
    resp = requests.post(
        "https://api.resend.com/emails",
        headers={
            "Authorization": f"Bearer {resend_api_key.strip()}",
            "Content-Type": "application/json",
            "User-Agent": "daily-briefing/1.0",
        },
        json={
            "from": "每日专属日报 <onboarding@resend.dev>",
            "to": [recipient.strip()],
            "subject": subject,
            "html": html_body,
            "text": plain_fallback,
        },
        timeout=30,
    )
    if not resp.ok:
        raise RuntimeError(f"Resend API 发送失败（HTTP {resp.status_code}）：{resp.text[:300]}")

"""Outgoing email via any SMTP provider (Gmail app password, SendGrid,
Postmark, ...). Configured entirely through env vars — see config.py.
"""

import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

from ..config import CC_EMAIL, CC_NAME, FROM_EMAIL, FROM_NAME, SMTP_HOST, SMTP_PASSWORD, SMTP_PORT, SMTP_USER


def configured() -> bool:
    return bool(SMTP_HOST and SMTP_USER and SMTP_PASSWORD)


def send_email(to: str, subject: str, text_body: str, html_body: str | None = None) -> None:
    """Sends one email. Raises RuntimeError/smtplib errors on failure —
    callers should catch per-recipient so one bad address doesn't stop a
    batch send."""
    if not configured():
        raise RuntimeError("Email isn't configured on this server (SMTP_HOST/SMTP_USER/SMTP_PASSWORD unset).")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"{FROM_NAME} <{FROM_EMAIL}>"
    msg["To"] = to
    rcpts = [to]
    if CC_EMAIL and CC_EMAIL.lower() != to.lower():
        msg["Cc"] = formataddr((CC_NAME, CC_EMAIL))
        rcpts.append(CC_EMAIL)
    msg.attach(MIMEText(text_body, "plain"))
    if html_body:
        msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
        server.starttls()
        server.login(SMTP_USER, SMTP_PASSWORD)
        server.sendmail(FROM_EMAIL, rcpts, msg.as_string())

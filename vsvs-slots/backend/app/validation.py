"""Small, easy-to-change validation helpers."""

from .config import ALLOWED_EMAIL_DOMAINS


def is_allowed_student_email(email: str) -> bool:
    """True when the email's domain is one of ALLOWED_EMAIL_DOMAINS.

    To accept more domains later, set ALLOWED_EMAIL_DOMAINS in the environment
    (comma-separated) — no code change needed. To switch to a different rule
    (e.g. a regex or an allowlist file), change only this function.
    """
    domain = email.rsplit("@", 1)[-1].lower() if "@" in email else ""
    return domain in ALLOWED_EMAIL_DOMAINS


def allowed_domains_text() -> str:
    return " or ".join(f"@{d}" for d in ALLOWED_EMAIL_DOMAINS)

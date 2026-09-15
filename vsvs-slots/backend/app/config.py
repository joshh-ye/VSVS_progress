"""Central place for environment-driven settings.

Everything here has a local-dev default so `docker compose up --build`
works with no .env file. Cloud deployment will override via env vars.
"""

import os


def _csv(value: str) -> list[str]:
    return [v.strip().lower() for v in value.split(",") if v.strip()]


# Email domains a student may register with. Comma-separated to allow more
# later (e.g. "vanderbilt.edu,vumc.org"). Compared case-insensitively against
# the part after the final "@". See validation.py for the check itself.
ALLOWED_EMAIL_DOMAINS: list[str] = _csv(os.environ.get("ALLOWED_EMAIL_DOMAINS", "vanderbilt.edu"))

# The single control (admin) account, created on first startup if absent.
CONTROL_NAME = os.environ.get("CONTROL_NAME", "VSVS Control")
CONTROL_EMAIL = os.environ.get("CONTROL_EMAIL", "control@vsvs.org").lower()
CONTROL_PASSWORD = os.environ.get("CONTROL_PASSWORD", "control1234")

# Seed demo teachers / students / sections when the database is empty.
SEED_DEMO = os.environ.get("SEED_DEMO", "1") not in ("0", "false", "no")

# How far ahead calendar imports are considered (days from today).
PROGRAM_DAYS = int(os.environ.get("PROGRAM_DAYS", "120"))

# Daily window used when turning busy events into free windows and when
# drawing the weekly preview. Anything outside is never "available".
DAY_START_HOUR = int(os.environ.get("DAY_START_HOUR", "7"))
DAY_END_HOUR = int(os.environ.get("DAY_END_HOUR", "21"))

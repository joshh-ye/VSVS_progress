"""Google OAuth + Calendar freeBusy integration.

Configured via env vars (see docker-compose.yml / README):
  GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET — OAuth client (Web application)
  GOOGLE_REDIRECT_URI — must match the client config,
      default http://localhost:8000/auth/google/callback
  CALENDAR_TZ — timezone slots are entered in (default America/Chicago);
      Google returns UTC, we convert before comparing to naive slot times.
  GOOGLE_SYNC_DAYS — sync window limit, default 60, hard cap 120.
"""

import base64
import json
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx

CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
REDIRECT_URI = os.environ.get(
    "GOOGLE_REDIRECT_URI", "http://localhost:8000/auth/google/callback"
)
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:3000")
CAL_TZ = ZoneInfo(os.environ.get("CALENDAR_TZ", "America/Chicago"))
SYNC_DAYS = min(int(os.environ.get("GOOGLE_SYNC_DAYS", "60")), 120)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
FREEBUSY_URL = "https://www.googleapis.com/calendar/v3/freeBusy"
SCOPES = "openid email profile https://www.googleapis.com/auth/calendar.readonly"


def configured() -> bool:
    return bool(CLIENT_ID and CLIENT_SECRET)


def auth_url(state: str) -> str:
    params = httpx.QueryParams(
        client_id=CLIENT_ID,
        redirect_uri=REDIRECT_URI,
        response_type="code",
        scope=SCOPES,
        access_type="offline",  # get a refresh token so sync works later
        prompt="consent",
        state=state,
    )
    return f"{AUTH_URL}?{params}"


def exchange_code(code: str) -> dict:
    r = httpx.post(
        TOKEN_URL,
        data={
            "code": code,
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "redirect_uri": REDIRECT_URI,
            "grant_type": "authorization_code",
        },
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


def id_token_claims(id_token: str) -> dict:
    """Decode the JWT payload. Signature is NOT verified — acceptable only
    because we just received this token directly from Google over TLS in the
    code exchange. Cloud phase: verify against Google's JWKS."""
    payload = id_token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    return json.loads(base64.urlsafe_b64decode(payload))


def refresh_access_token(refresh_token: str) -> tuple[str, datetime]:
    r = httpx.post(
        TOKEN_URL,
        data={
            "refresh_token": refresh_token,
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "grant_type": "refresh_token",
        },
        timeout=15,
    )
    r.raise_for_status()
    body = r.json()
    expiry = datetime.utcnow() + timedelta(seconds=body.get("expires_in", 3600))
    return body["access_token"], expiry


def _to_local_naive(rfc3339: str) -> datetime:
    dt = datetime.fromisoformat(rfc3339.replace("Z", "+00:00"))
    return dt.astimezone(CAL_TZ).replace(tzinfo=None)


def fetch_busy(access_token: str) -> tuple[datetime, datetime, list[tuple[datetime, datetime]]]:
    """freeBusy for the primary calendar over the next SYNC_DAYS days.
    Returns (range_start, range_end, busy) as naive local datetimes."""
    now = datetime.now(timezone.utc)
    time_min = now
    time_max = now + timedelta(days=SYNC_DAYS)
    r = httpx.post(
        FREEBUSY_URL,
        headers={"Authorization": f"Bearer {access_token}"},
        json={
            "timeMin": time_min.isoformat(),
            "timeMax": time_max.isoformat(),
            "items": [{"id": "primary"}],
        },
        timeout=20,
    )
    r.raise_for_status()
    periods = r.json()["calendars"]["primary"].get("busy", [])
    busy = [(_to_local_naive(p["start"]), _to_local_naive(p["end"])) for p in periods]
    return (
        time_min.astimezone(CAL_TZ).replace(tzinfo=None),
        time_max.astimezone(CAL_TZ).replace(tzinfo=None),
        sorted(busy)[:500],
    )

# VSVS Slots

Slot-based scheduling app replacing the batch spreadsheet sorter. Teachers
publish calendar slots; volunteers sign up against their real availability;
a waitlist plus an automatic reshuffle engine keeps fill rate maximal.

## Stack

- **Backend:** FastAPI + SQLAlchemy + PostgreSQL (`backend/`)
- **Frontend:** static single-page app served by nginx (`frontend/`)
- **Local orchestration:** Docker Compose. Cloud deploy comes later; nothing
  here assumes localhost beyond the compose file and the frontend's API URL.

## Run it

```bash
cd vsvs-slots
docker compose up --build
```

- Frontend: http://localhost:3000
- API + interactive docs: http://localhost:8000/docs
- Postman: import `postman_collection.json` (registers users, saves tokens
  into collection variables automatically).

## Google sign-in + calendar sync (optional)

The app supports real "Sign in with Google" and a live Google Calendar sync
(read-only freeBusy, limited to the next 30 days — `GOOGLE_SYNC_DAYS`).
Without credentials the buttons show a clear "not configured" message and
email sign-in still works.

Setup (one time):
1. In [Google Cloud Console](https://console.cloud.google.com/) create a
   project → "APIs & Services" → enable the **Google Calendar API**.
2. Configure the OAuth consent screen (External, test users = your accounts).
3. Create an **OAuth client ID** (type: Web application) with authorized
   redirect URI `http://localhost:8000/auth/google/callback`.
4. Put the credentials in `vsvs-slots/.env` (gitignored):

```
GOOGLE_CLIENT_ID=...apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=...
```

5. `docker compose up -d --build` — compose passes them to the backend.

Flow: "Sign in with Google" (pick teacher/volunteer first) → Google consent →
account is created/linked automatically. Volunteers then get a **Sync Google
Calendar** button: busy events for the next 30 days are pulled via freeBusy,
gaps become free windows, and any slot overlapping a busy event shows a
red conflict note naming the exact busy time (e.g. "busy Tue Sep 1 10:30–12:00").
Slot times are interpreted in `CALENDAR_TZ` (default America/Chicago).

## Test accounts

These already exist in the local dev database (seeded while building/testing
this app). They're dummy accounts against a local-only Postgres container —
not real people, not usable outside your machine — so it's fine to keep them
here for quick demos. If you wiped the DB (`docker compose down -v`), just
re-register with the same emails to recreate them.

| Role | Email | Password |
|---|---|---|
| Teacher | `t@x.com` | `pass1234` |
| Volunteer | `a@x.com` | `pass1234` |
| Volunteer | `b@x.com` | `pass1234` |

## How it works

**Teacher side** — register with role `teacher`, create slots (title, date,
time window, capacity, location), delete slots, and trigger a reshuffle.

**Volunteer side** — register with role `volunteer`, then either:
- add free windows manually,
- upload a `.ics` calendar export (events are treated as busy; the gaps
  become free windows), or
- POST busy blocks to `/availability/google-sync` — the local stand-in for
  Google's freeBusy API. Real OAuth-based Google Calendar sync is a cloud-phase
  item; the data model and endpoint contract are already what it will need.

Each slot shows a **"you're free" / "conflicts with your calendar"** flag
computed from those windows. Signing up on an open slot confirms instantly;
a full slot puts you on the **waitlist** and immediately triggers a reshuffle.

**Reshuffle engine** (`backend/app/services/matching.py`): placement is
solved as bipartite matching with capacities (max-flow via augmenting
paths), not a greedy pass. If a slot is full but one of its confirmed
volunteers fits another open slot, the engine relocates them — recursively,
along whole chains — to seat the waitlisted person. Current assignments seed
the matching, so people are only moved when the move places someone who was
otherwise stuck. Cancelling a confirmed seat also triggers a reshuffle so
the waitlist backfills automatically.

## API summary

| Method | Path | Who |
|---|---|---|
| POST | /auth/register, /auth/login | anyone |
| GET/POST | /slots | any / teacher |
| DELETE | /slots/{id} | owning teacher |
| POST/DELETE | /slots/{id}/signup | volunteer |
| POST | /slots/reshuffle | teacher |
| GET/POST/DELETE | /availability | volunteer |
| POST | /availability/google-sync | volunteer |
| POST | /availability/ics-upload | volunteer |

Auth is a signed bearer token (`Authorization: Bearer <token>`), returned by
register/login. Local-dev grade — swap for proper JWT/OAuth in the cloud phase.

# VSVS Volunteer Scheduling

Scheduling site for Vanderbilt Student Volunteers for Science. Teachers
publish class sections that need volunteers; students import their calendar,
confirm when they're free, and sign up; a matching engine assigns each student
a seat and keeps the fill rate maximal; VSVS control sees the whole program,
picks team leaders, and authorizes teachers.

## Stack

- **Backend:** FastAPI + SQLAlchemy + PostgreSQL (`backend/`)
- **Frontend:** static pages served by nginx (`frontend/`) — no build step
- **Local orchestration:** Docker Compose. Cloud deployment comes later.

## Run it

```bash
cd vsvs-slots
docker compose up --build
```

No `.env` file is required — every setting has a working local default (see
[Configuration](#configuration-env-vars-all-optional) below). `.env` is only
needed for optional live Google Calendar sign-in.

| Who | URL |
|---|---|
| Students | http://localhost:3000 |
| Teachers | http://localhost:3000/teacher.html |
| Control (VSVS admin) | http://localhost:3000/control.html |
| API docs | http://localhost:8000/docs |

If `localhost:3000` doesn't load in your browser (some machines fail to
resolve `localhost` due to VPN/DNS settings) use **http://127.0.0.1:3000**
instead — same app, just the raw IP.

The first start creates the control account and seeds demo data into an empty
database (teachers, ~50 class sections over the next six weeks, students with
imported calendars, sign-ups, matching results, team leaders). To start over:
`docker compose down -v && docker compose up --build`.

## Demo accounts

All local-only dummy accounts. Password for every demo student and teacher is
`vsvs1234`.

| Role | Email | Password | Notes |
|---|---|---|---|
| Control | `control@vsvs.org` | `control1234` | set via `CONTROL_EMAIL` / `CONTROL_PASSWORD` |
| Student (fresh) | `demo.student@vanderbilt.edu` | `vsvs1234` | nothing imported yet — start the onboarding here |
| Student (assigned) | `joshua.ye@vanderbilt.edu` | `vsvs1234` | calendar imported, assigned, team leader |
| Students | `jane.doe@`, `alex.smith@`, `maya.chen@`, … `@vanderbilt.edu` | `vsvs1234` | 14 seeded students |
| Teacher | `asmith@jeffersonms.org` | `vsvs1234` | Jefferson Middle School |
| Teacher | `dgarcia@lincolnes.org` | `vsvs1234` | Lincoln Elementary |
| Teacher (not activated) | `ppatel@hillsboro.org` | passcode `TEACH-2026` | activate at the teacher site |

A sample calendar export for the student demo is in `demo/sample-calendar.ics`
(recurring classes, a lab, a job shift, an all-day trip; Aug–Dec 2026).

## The two demos

**Student:** open http://localhost:3000 → *Create an account* (must be
`@vanderbilt.edu`) → *Import your calendar* → upload `demo/sample-calendar.ics`
→ *Review availability* (week view: green free, red busy, VSVS visits on top;
*Edit availability* to drag-fix mistakes) → *Confirm availability* →
month calendar of opportunities → *Sign up* → *My Schedule* shows the
assignment and team leader.

**Control:** open http://localhost:3000/control.html → log in as control →
summary tiles + every section grouped by school and date, with filters →
click a section for names, emails, team leader picker, manual assign/remove
and the waitlist → *Students* tab (calendar/confirmation status, who's willing
to lead) → *Teachers* tab (issue/reset passcodes) → *Matching* tab (run it and
read who moved, who was promoted, who is still waiting).

## How it works

**Accounts.** Students self-register with a Vanderbilt email
(`ALLOWED_EMAIL_DOMAINS`, see `backend/app/validation.py`) and may tick
*willing to be a team leader*. Teachers can only activate an account with a
passcode issued by control (`/auth/teacher/register` checks it server-side).
There is one control account, created from env vars. No public role selector.

**Class sections** (`ClassSection`): school, section name, teacher, date,
time, capacity, location, and one `team_leader_id` chosen by control from the
students assigned to it. Sign-ups (`Signup`) are `assigned` or `waitlisted`;
`locked` + `assigned_by` mark manual placements by control, which the
matching engine never moves.

**Calendar → availability.** A `.ics` upload (recurring events, time zones and
all-day events handled by `services/ics.py`) or a live Google Calendar sync
stores busy blocks and inverts them into free windows between 7 AM and 9 PM
for the program window. Students must click *Confirm availability*; any
re-import or manual edit clears the confirmation.

**Matching** (`services/matching.py`): bipartite matching with capacities
(max-flow via augmenting paths). Every sign-up is a request; each student gets
one seat. When a section is full, an assigned student who is free for another
open section can be moved along a chain so the waitlisted student fits.
Runs on every sign-up, cancellation, section deletion, control removal, or on
demand from the control dashboard, which shows the resulting moves.

**Privacy.** Student API responses contain counts, their own status and the
team leader's name only. Names and emails appear in the control and teacher
views.

## Google Calendar (optional)

Without credentials the *Connect Google Calendar* button explains it isn't set
up and students use a `.ics` file. To enable it:

1. In Google Cloud Console create a project, enable the **Google Calendar
   API**, configure the OAuth consent screen (test users = your accounts).
2. Create an **OAuth client ID** (Web application) with redirect URI
   `http://localhost:8000/auth/google/callback`.
3. Put the credentials in `vsvs-slots/.env` (gitignored):

```
GOOGLE_CLIENT_ID=...apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=...
```

A logged-in student clicks *Connect Google Calendar*, consents, and busy times
for the next `GOOGLE_SYNC_DAYS` (default 60) are pulled via the free/busy API.

## Configuration (env vars, all optional)

| Var | Default | Purpose |
|---|---|---|
| `ALLOWED_EMAIL_DOMAINS` | `vanderbilt.edu` | comma-separated student email domains |
| `CONTROL_EMAIL` / `CONTROL_PASSWORD` | `control@vsvs.org` / `control1234` | the control account |
| `SEED_DEMO` | `1` | seed demo data into an empty database |
| `PROGRAM_DAYS` | `120` | how far ahead calendar imports are considered |
| `DAY_START_HOUR` / `DAY_END_HOUR` | `7` / `21` | daily window that can be "available" |
| `CALENDAR_TZ` | `America/Chicago` | time zone section times are entered in |
| `APP_SECRET` | `local-dev-secret` | token signing secret |

## API summary

| Method | Path | Who |
|---|---|---|
| POST | /auth/register, /auth/login | anyone (register = students only) |
| POST | /auth/teacher/register | teacher with passcode |
| GET | /auth/google/connect, /auth/google/callback | student |
| GET | /me/summary · PATCH /me/preferences | student |
| GET | /sections | any signed-in user |
| GET | /sections/mine · POST /sections · DELETE /sections/{id} | teacher |
| POST/DELETE | /sections/{id}/signup | student |
| GET | /availability, /availability/summary | student |
| POST | /availability, /availability/busy, /availability/confirm | student |
| DELETE | /availability/{id}, /availability/busy/{id} | student |
| POST | /availability/ics-upload, /availability/google-live-sync, /availability/google-sync | student |
| GET | /control/summary, /control/sections, /control/students, /control/leader-volunteers | control |
| POST | /control/matching/run | control |
| PUT | /control/sections/{id}/team-leader | control |
| POST/DELETE | /control/sections/{id}/assign[/{student_id}] | control |
| GET/POST | /control/teachers · POST /control/teachers/{id}/reset, /toggle | control |

Auth is a signed bearer token returned by login. Local-dev grade — swap for
proper JWT/OAuth in the cloud phase. `postman_collection.json` covers all of
the above and stores tokens in collection variables.

## Schema upgrades

`backend/app/migrate.py` runs on startup and idempotently upgrades a database
from the previous "slots" schema (renames the volunteer role to student, adds
the new columns, drops the legacy `slots`/`signups` tables which only ever held
local demo data). Fresh databases are created by SQLAlchemy `create_all`.

# VSVS Volunteer Scheduling

Scheduling site for Vanderbilt Student Volunteers for Science. Teachers
publish weekly classes that need volunteers; students import their calendar,
confirm when they're free, and sign up; when control runs matching, each
student gets a seat in one weekly class and as many students as possible are
placed; VSVS control sees the whole program, picks team leaders, closes
classes that are too small, authorizes teachers and emails everyone.

![Control dashboard](screenshots/control-dashboard.png)

## Stack

- **Backend:** FastAPI + SQLAlchemy + PostgreSQL (`backend/`)
- **Frontend:** static pages served by nginx (`frontend/`) — no build step
- **Local:** Docker Compose
- **Deployed:** Fly.io, as `vsvs-slots-web` (`frontend/fly.toml`) and
  `vsvs-slots-api` (`backend/fly.toml`)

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

## The demos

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
read who moved, who was promoted, who is still waiting). The dashboard also
has *Rebalance…* (re-sort everyone into classes of 3–6, previewed as a dry run
first), *Exclude empty classes*, *Pick team leaders*, and the email buttons.
Every email opens a preview where you can edit the wording, see each
recipient's copy and untick people before sending.

**Teacher:** open http://localhost:3000/teacher.html → log in as
`asmith@jeffersonms.org` (or activate `ppatel@hillsboro.org` with its
passcode) → add or edit a weekly class → *Skip this week* on a class to push
its remaining visits back into the makeup week → *Undo skip* to restore it.

## How it works

**Accounts.** Students self-register with a Vanderbilt email
(`ALLOWED_EMAIL_DOMAINS`, see `backend/app/validation.py`) and may tick
*willing to be a team leader*. Teachers can only activate an account with a
passcode issued by control (`/auth/teacher/register` checks it server-side).
There is one control account, created from env vars. No public role selector.

**Class sections** (`ClassSection`): school, section name, teacher, date,
time, capacity (3–6 by default), location, and one `team_leader_id` chosen by
control from the students assigned to it. Each row is one visit; all visits
of the same teacher + class name form a **weekly class** that shares one
roster. Signing up or cancelling applies to every upcoming visit. Control can
exclude a class from matching (by hand, or as low volume when it's empty);
its sign-ups stay as waitlist entries and its students are placed elsewhere. Sign-ups (`Signup`) are `assigned` or `waitlisted`;
`locked` + `assigned_by` mark manual placements by control, which the
matching engine never moves.

**Calendar → availability.** A `.ics` upload (recurring events, time zones and
all-day events handled by `services/ics.py`) or a live Google Calendar sync
stores busy blocks and inverts them into free windows between 7 AM and 9 PM
for the program window. Students must click *Confirm availability*; any
re-import or manual edit clears the confirmation.

**Matching** (`services/matching.py`): bipartite matching with capacities
(max-flow via augmenting paths). Every sign-up is a request; each student gets
one seat in one weekly class (all of that class's visits together). When a
class is full, an assigned student who is free for another open class can be
moved along a chain so the waitlisted student fits. Matching runs only when
control starts it from the control dashboard, which shows the resulting moves.
Sign-ups, cancellations and section edits never reshuffle anyone by
themselves.

**Rebalance** (`POST /control/matching/run?rebalance=true`, with
`dry_run=true` for the preview): re-sorts students from scratch into classes
they asked for. Regular teachers' classes get their minimum first, then fill
up; low-priority teachers only take students left over. Classes that would
run under the minimum are closed (smallest and low-priority first, never one
holding a manual placement), and students whose every choice closed are
placed in an open class they're free for.

**Candidate days** (`services/candidates.py`): when a classroom has more than
one workable weekday, one ordinary class is published per option (same
`candidate_group`). Student sign-ups decide which day the classroom keeps.

**Skipping a week** (`POST /sections/{id}/skip`): cancels that visit, moves
every later visit one slot earlier, and puts the last one in the makeup week
(same weekday, between `MAKEUP_WEEK_START` and `MAKEUP_WEEK_END`). Each class
can do this once. `POST /sections/{id}/unskip` restores the original dates
from a saved snapshot.

**Email** (`services/campaigns.py`): mass emails are editable templates with
`{placeholders}`. Control previews every recipient's copy, can change the
wording for one send or save it as the default, and unticks anyone before
sending. Nothing is sent automatically. Every email Cc's `CC_NAME`/`CC_EMAIL`
when set.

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
| `FRONTEND_URL` | `http://localhost:3000` | site address used in links, e.g. teacher login emails |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` | empty / `587` | outgoing mail server |
| `FROM_EMAIL` / `FROM_NAME` | control email / `VSVS` | sender of every email |
| `CC_NAME` / `CC_EMAIL` | empty | Cc'd on every outgoing email |
| `MAKEUP_WEEK_START` / `MAKEUP_WEEK_END` | `2026-11-09` / `2026-11-12` | the one makeup week skipped visits move into |

## API summary

The full, always-current list is at http://localhost:8000/docs. Routes are
grouped by prefix:

| Prefix | Who | What |
|---|---|---|
| `/auth` | anyone | student register/login, teacher passcode activation, Google Calendar connect |
| `/me` | student | own summary and preferences (e.g. willing to lead) |
| `/availability` | student | free/busy windows, `.ics` and Google imports, confirm |
| `/sections` | teachers, students | list classes; teachers add/edit/delete, skip and unskip a week; students sign up and cancel |
| `/control` | control | dashboard data, matching and rebalance, manual assign, team leaders (by hand or auto), exclude classes, teachers and passcodes, low-priority teachers, candidate days, email templates and campaigns, CSV export |

Auth is a signed bearer token returned by login. `postman_collection.json`
covers the original routes and stores tokens in collection variables.

## Schema upgrades

`backend/app/migrate.py` runs on startup and idempotently upgrades a database
from the previous "slots" schema (renames the volunteer role to student, adds
the new columns, drops the legacy `slots`/`signups` tables which only ever held
local demo data). Fresh databases are created by SQLAlchemy `create_all`.

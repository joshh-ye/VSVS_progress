# VSVS Progress

**Volunteer scheduling tools for Vanderbilt Student Volunteers for Science (VSVS).**

VSVS sends teams of Vanderbilt students into local classrooms to teach science
lessons. Each semester, every volunteer's schedule (190 applicants in Spring
2026) has to be matched against teachers' class times. This repo collects the
tools I've worked on for that job. The main one is
**[vsvs-slots](vsvs-slots/)**, a scheduling website that replaces the old
spreadsheet-and-script workflow.

[vsvs-slots](#vsvs-slots-the-website) · [Design choices](#design-choices) · [Run it](#run-it) · [Other tools](#other-tools-in-this-repo) · [Results](#results-so-far) · [My role](#my-role)

![VSVS control dashboard: summary tiles and the class-section tools](vsvs-slots/screenshots/control-dashboard.png)

*The control dashboard: students, classes, assignments, open seats and
calendar imports at a glance, with the tools for matching, rebalancing, team
leaders and closing classes.*

---

## vsvs-slots (the website)

One site with three views, one for each kind of user. It runs on FastAPI,
PostgreSQL and plain HTML/JS pages, and is deployed on Fly.io.

### Students

- Register with a Vanderbilt email and say whether they're willing to be a
  team leader.
- Import their calendar from an `.ics` file or Google Calendar. Busy times are
  turned into free windows (7 AM–9 PM), handling recurring events, time zones
  and all-day events.
- Fix mistakes by dragging on a week view, then **confirm** their availability.
  Re-importing or editing clears the confirmation, so control always knows whose
  availability is current.
- Sign up for weekly classes (and join waitlists), then see their class, every
  visit date and their team leader under *My Schedule*.

### Teachers

- Activate an account with a passcode from VSVS. There's no public sign-up for
  teachers.
- Add, edit or remove their weekly class times.
- Skip one week for a break. The later visits shift up, and the last one moves
  into the makeup week. The skip can be undone.

### Control (VSVS admins)

- **Dashboard:** live counts, and every class grouped by school, with filters
  for date, teacher and status. Open a class to see its roster and waitlist, or
  to place and remove students by hand.
- **Matching and rebalancing:** run matching when ready, or rebalance everyone
  into classes of 3–6. Both show who moved, who was placed and who is still
  waiting. A rebalance is shown as a dry run before it's applied.
- **Classes:** close classes that are too small (by hand or all empty ones at
  once), and mark teachers as low priority.
- **Team leaders:** pick by hand, or fill every class automatically. The
  automatic pick prefers listed students, then students willing to lead.
- **Teachers:** issue and reset passcodes.
- **Email:** sign-up reminders, assignment announcements (with every date of
  the class), teacher notices and closed-class notices. Every send opens a
  preview where control can edit the wording, see each recipient's email and
  untick people. Every email Cc's a program contact.
- **Export:** download the student list as CSV.

**Privacy:** students see counts, their own status and their team leader's
name. Names and emails only appear in the teacher and control views.

## Design choices

These are the rules that make the site different from a generic sign-up sheet.
Each one came out of a specific change in the commit history.

- **Matching uses augmenting paths, not first-come-first-served.**
  Assigning students is a bipartite matching problem with class capacities
  ([`matching.py`](vsvs-slots/backend/app/services/matching.py)). If a class is
  full, an assigned student who is also free for another class can be moved so
  that a waitlisted student fits. Students that control placed by hand are
  never moved.
- **A student signs up for a whole weekly class, not a single date.** Signing
  up or cancelling applies to every week of that class, so each class keeps the
  same team all semester.
- **Only control runs matching.** Sign-ups don't reshuffle anyone on their own,
  and students get no automatic "your assignment changed" emails. Control runs
  matching, then announces assignments when it's ready.
- **Classes hold 3–6 students.** A rebalance fills regular teachers' classes
  to the minimum first. Low-priority teachers only get leftover students.
  Classes that can't reach 3 are closed, and their students are moved to
  another class they're free for.
- **Student demand picks the day.** When a classroom could work on more than
  one weekday, the site publishes one class per option instead of guessing
  ([`candidates.py`](vsvs-slots/backend/app/services/candidates.py)). Sign-ups
  decide which day the classroom keeps.
- **One skip per class, into a shared makeup week.** A teacher can skip a week
  for a break. That visit is cancelled, every later week moves up one slot,
  and the last visit lands in the makeup week (Nov 9–12 by default). Each class
  can do this once.

## Run it

You need Docker.

```bash
cd vsvs-slots
docker compose up --build
```

| Who | URL |
|---|---|
| Students | http://localhost:3000 |
| Teachers | http://localhost:3000/teacher.html |
| Control | http://localhost:3000/control.html |
| API docs | http://localhost:8000/docs |

No `.env` file is needed. An empty database is seeded with demo teachers, classes
and students. The demo accounts and a sample calendar
([`vsvs-slots/demo/sample-calendar.ics`](vsvs-slots/demo/sample-calendar.ics))
are listed in the [vsvs-slots README](vsvs-slots/README.md#demo-accounts),
along with configuration, Google Calendar setup and the API.

## Other tools in this repo

| Folder | What it is |
|---|---|
| [`New_VSVS_Scheduler/`](New_VSVS_Scheduler/) | The older batch scheduler (started in 2019 by earlier VSVS IT members, see [`docs/authors.txt`](New_VSVS_Scheduler/docs/authors.txt)). It reads application exports and writes team assignments to CSV. I fixed its matching and adapted it for Fall 2026. |
| [`VSVS_emailer-main/`](VSVS_emailer-main/) | "VSVS Machine": a desktop Python app that turns sorter output into labels, checkout sheets and Outlook emails. |

## Results so far

**Old scheduler: 51% → 80% of volunteers placed.** On the Spring 2026
applicant data (190 volunteers), the sorter's "most constrained first"
heuristic was ranking volunteers against stale counts left over from earlier
rounds. Fixing that, and making the final round repeat until it stopped placing
anyone, raised placements from 97 to 151. The 39 volunteers still unplaced had
no schedule overlap with any classroom at all, so the remaining limit is the
data, not the algorithm. Full write-up in the
[scheduler README](New_VSVS_Scheduler/README.md#scheduler-improvements-aug-2026).

<img src="New_VSVS_Scheduler/improvements/sort-rate-trend.png" alt="Volunteer sort rate: 51% before, 80% after" width="420">

## My role

I'm Joshua Ye. Every commit in this repo is mine.

- **Designed vsvs-slots.** I decided how the site should work, from August to
  September 2026, as the program's needs became clear: one roster per weekly
  class, matching only when control runs it, 3–6 students per class,
  low-priority teachers, and the one-skip makeup week.
- **Ran it with real data.** I loaded the Fall 2026 teacher and volunteer
  applications, deployed the site to Fly.io, and kept real student data out of
  Git (see [`vsvs-slots/.gitignore`](vsvs-slots/.gitignore)).
- **Improved the old scheduler.** I made the 2026 changes to
  `New_VSVS_Scheduler`, including the placement fix described above.

`New_VSVS_Scheduler` builds on code by earlier VSVS IT members (listed in its
`docs/authors.txt`). Only the 2026 changes are mine.

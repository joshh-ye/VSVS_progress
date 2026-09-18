"""Load the solved fall schedule (tools/solve_days.py output) into the
database as one weekly series of ClassSections per class period.

Dry-run by default. On the Fly machine:

    python -m app.import_schedule                       # preview
    python -m app.import_schedule --apply               # replace sections
    python -m app.import_schedule --apply --deactivate-missing

Replaces every existing section (refuses if any student is already assigned
unless --force). Teachers must already have accounts; missing ones are
listed and nothing is written. --deactivate-missing disables the passcode of
any teacher authorization whose email isn't in the schedule (e.g. teachers
from a previous cycle) so they aren't emailed.
"""

import argparse
import csv
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from .database import SessionLocal
from .models import ClassSection, Role, Signup, SignupStatus, TeacherAuthorization, User

WEEKDAY = {"Monday": 0, "Tuesday": 1, "Wednesday": 2, "Thursday": 3, "Friday": 4}


def series(day_name: str, start: date, end: date) -> list[date]:
    d = start
    while d.weekday() != WEEKDAY[day_name]:
        d += timedelta(days=1)
    out = []
    while d <= end:
        out.append(d)
        d += timedelta(days=7)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=Path(__file__).parent / "data/fall2026_schedule.csv")
    ap.add_argument("--start", type=date.fromisoformat, default=date(2026, 10, 7), help="first possible visit date")
    ap.add_argument("--end", type=date.fromisoformat, default=date(2026, 11, 3), help="last possible visit date")
    ap.add_argument("--capacity", type=int, default=3)
    ap.add_argument("--min-size", type=int, default=2)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force", action="store_true", help="replace sections even if students are assigned")
    ap.add_argument("--deactivate-missing", action="store_true")
    args = ap.parse_args()

    rows = list(csv.DictReader(open(args.csv)))
    by_teacher = defaultdict(list)
    for r in rows:
        by_teacher[r["email"].lower()].append(r)

    db = SessionLocal()
    users = {u.email: u for u in db.query(User).filter(User.role == Role.teacher).all()}
    missing = [e for e in by_teacher if e not in users]
    if missing:
        print("These teachers have no account yet — authorize them in the control panel first:")
        for e in missing:
            print("  ", by_teacher[e][0]["teacher"], e)
        return

    assigned = db.query(Signup).filter(Signup.status == SignupStatus.assigned).count()
    existing = db.query(ClassSection).count()
    print(f"existing sections: {existing} (assigned signups: {assigned})")
    if assigned and not args.force:
        print("Students are already assigned; re-run with --force to replace sections anyway.")
        return

    planned = []
    for email, classes in by_teacher.items():
        for c in classes:
            dates = series(c["day"], args.start, args.end)
            planned.append((users[email], c, dates))
    total = sum(len(d) for _, _, d in planned)
    print(f"planned: {len(planned)} classes x weekly visits = {total} sections, "
          f"capacity {args.capacity}, min {args.min_size}, {args.start} → {args.end}")
    for u, c, dates in planned:
        print(f"  {c['day']:9} {c['start']}-{c['end']}  {c['school'][:28]:28} {u.name} ({c['class']})  "
              f"{dates[0]} … {dates[-1]} ({len(dates)} visits)")

    stale = [a for a in db.query(TeacherAuthorization).all() if a.email.lower() not in by_teacher and a.active]
    if stale:
        print(f"\nteacher authorizations not in this schedule ({'will deactivate' if args.deactivate_missing else 'left as-is'}):")
        for a in stale:
            print("  ", a.name, a.email, a.school)

    if not args.apply:
        print("\ndry run — nothing written. Re-run with --apply.")
        return

    db.query(Signup).delete()
    db.query(ClassSection).delete()
    for u, c, dates in planned:
        grade = c["grade"] if "grade" in c["grade"].lower() else f"{c['grade']} Grade"
        for d in dates:
            db.add(ClassSection(
                teacher_id=u.id,
                school=c["school"],
                name=f"{grade} — {u.name} ({c['class']})",
                location=c["school"],
                notes=c.get("notes", ""),
                day=d,
                start_time=datetime.strptime(c["start"], "%H:%M").time(),
                end_time=datetime.strptime(c["end"], "%H:%M").time(),
                capacity=args.capacity,
                min_size=args.min_size,
            ))
    if args.deactivate_missing:
        for a in stale:
            a.active = False
    db.commit()
    print(f"\nwrote {total} sections")


if __name__ == "__main__":
    main()

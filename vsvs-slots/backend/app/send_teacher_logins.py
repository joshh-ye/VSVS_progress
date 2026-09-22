"""Give every teacher in the fall schedule a unique password and email it to
them along with their class slots to double-check.

Dry-run by default. On the Fly machine:

    python -m app.send_teacher_logins                 # preview, sends nothing
    python -m app.send_teacher_logins --apply         # set passwords + email
    python -m app.send_teacher_logins --apply --only a@x.org,b@y.org
    python -m app.send_teacher_logins --apply --dates-only   # date-change notice, passwords untouched

Each password is only changed after its email was accepted by the SMTP
server, so a failed send leaves that teacher's old password untouched.
"""

import argparse
import csv
import secrets
from collections import defaultdict
from pathlib import Path

from .auth import hash_password
from .config import FRONTEND_URL
from .database import SessionLocal
from .models import ClassSection, Role, User
from .services import mailer

ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no look-alikes (i, l, o, 0, 1)


def new_password() -> str:
    raw = "".join(secrets.choice(ALPHABET) for _ in range(12))
    return f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"


def slot_lines(sections: list[ClassSection]) -> list[str]:
    """One line per class (weekly series), not one per visit date."""
    groups: dict[str, list[ClassSection]] = defaultdict(list)
    for s in sections:
        groups[s.name].append(s)
    lines = []
    for name, secs in groups.items():
        secs.sort(key=lambda s: s.day)
        a, b = secs[0], secs[-1]
        lines.append(
            f"{name}: {a.day.strftime('%A')}s {a.start_time.strftime('%-I:%M %p')}–{a.end_time.strftime('%-I:%M %p')}, "
            f"{a.day.strftime('%b %-d')} – {b.day.strftime('%b %-d')} ({len(secs)} visits)"
        )
    return sorted(lines)


def send(user: User, password: str, lines: list[str]) -> None:
    url = f"{FRONTEND_URL}/teacher.html"
    text = (
        f"Hi {user.name},\n\n"
        f"Your VSVS teacher account is ready. Our system created your class slots from your application responses, "
        f"and we need you to check that they are correct.\n\n"
        f"  Login: {url}\n  Email: {user.email}\n  Password: {password}\n\n"
        f"Slots on file:\n" + "\n".join(f"  - {l}" for l in lines) + "\n\n"
        f"Please log in, review the days and times above, and fix anything that is wrong before volunteers sign up.\n\n"
        f"Questions? Just reply to this email.\n\n— VSVS"
    )
    html = (
        f"<p>Hi {user.name},</p>"
        f"<p>Your VSVS teacher account is ready. Our system created your class slots from your application responses, "
        f"and we need you to check that they are correct.</p>"
        f"<p>Login: <a href='{url}'>{url}</a><br>Email: <b>{user.email}</b><br>"
        f"Password: <b style='font-size:18px;letter-spacing:1px'>{password}</b></p>"
        f"<p>Slots on file:</p><ul>" + "".join(f"<li>{l}</li>" for l in lines) + "</ul>"
        f"<p>Please log in, review the days and times above, and fix anything that is wrong before volunteers sign up.</p>"
        f"<p>Questions? Just reply to this email.</p><p>— VSVS</p>"
    )
    mailer.send_email(user.email, "VSVS: your teacher login and class slots", text, html)


def send_dates_notice(user: User, lines: list[str]) -> None:
    url = f"{FRONTEND_URL}/teacher.html"
    text = (
        f"Hi {user.name},\n\n"
        f"A correction to our earlier email: the VSVS visit dates have moved up one week. "
        f"Visits now start the week of September 28. Your login and password are unchanged.\n\n"
        f"Your updated slots:\n" + "\n".join(f"  - {l}" for l in lines) + "\n\n"
        f"Please log in at {url}, check that the days and times are right, and fix anything that isn't "
        f"before volunteers sign up.\n\nQuestions? Just reply to this email.\n\n— VSVS"
    )
    html = (
        f"<p>Hi {user.name},</p>"
        f"<p>A correction to our earlier email: the VSVS visit dates have moved up one week. "
        f"Visits now start the week of September 28. Your login and password are unchanged.</p>"
        f"<p>Your updated slots:</p><ul>" + "".join(f"<li>{l}</li>" for l in lines) + "</ul>"
        f"<p>Please log in at <a href='{url}'>{url}</a>, check that the days and times are right, and fix anything "
        f"that isn't before volunteers sign up.</p><p>Questions? Just reply to this email.</p><p>— VSVS</p>"
    )
    mailer.send_email(user.email, "VSVS: updated visit dates (please check your slots)", text, html)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=Path(__file__).parent / "data/fall2026_schedule.csv")
    ap.add_argument("--only", default="", help="comma-separated emails to send to instead of the whole schedule (e.g. a test account)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dates-only", action="store_true", help="send a date-change notice; do not touch passwords")
    args = ap.parse_args()

    if args.only:
        emails = {e.strip().lower() for e in args.only.split(",")}
    else:
        emails = {r["email"].lower() for r in csv.DictReader(open(args.csv))}
    if args.apply and not mailer.configured():
        print("SMTP is not configured; refusing to change passwords.")
        return

    db = SessionLocal()
    users = db.query(User).filter(User.role == Role.teacher, User.email.in_(emails)).order_by(User.name).all()
    for e in sorted(emails - {u.email for u in users}):
        print(f"NO ACCOUNT: {e}")

    done = failed = 0
    for u in users:
        sections = db.query(ClassSection).filter(ClassSection.teacher_id == u.id, ClassSection.is_candidate.is_(False)).all()
        lines = slot_lines(sections)
        if not args.apply:
            print(f"would email {u.name} <{u.email}>: {len(lines)} class(es), {len(sections)} sections")
            continue
        if args.dates_only:
            try:
                send_dates_notice(u, lines)
                done += 1
                print(f"SENT    {u.name} <{u.email}> (dates notice)")
            except Exception as e:
                failed += 1
                print(f"FAILED  {u.name} <{u.email}>: {e}")
            continue
        pw = new_password()
        try:
            send(u, pw, lines)
        except Exception as e:
            db.rollback()
            failed += 1
            print(f"FAILED  {u.name} <{u.email}>: {e}  (password unchanged)")
            continue
        u.password_hash = hash_password(pw)
        db.commit()
        done += 1
        print(f"SENT    {u.name} <{u.email}>  password={pw}")
    if args.apply:
        print(f"\n{done} sent, {failed} failed")
    else:
        print("\ndry run — nothing sent or changed. Re-run with --apply.")


if __name__ == "__main__":
    main()

"""Mass emails ("campaigns") sent from the control panel.

Every campaign is an editable plain-text template plus a recipient list.
Control previews exactly what each recipient will get, can edit the
wording and untick recipients, and only then sends — nothing here sends
on its own. Templates use {placeholders}; blank lines separate paragraphs.
"""

import html as html_lib
import secrets
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy.orm import Session

from ..auth import hash_password
from ..config import FRONTEND_URL
from ..models import ClassSection, EmailTemplate, Role, Signup, SignupStatus, TeacherAuthorization, User
from .matching import series_key

TEACHER_URL = f"{FRONTEND_URL}/teacher.html"

# key -> (title, default subject, default body, placeholder help)
DEFAULT_TEMPLATES: dict[str, tuple[str, str, str, dict[str, str]]] = {
    "signup_reminder": (
        "Remind students who haven't signed up",
        "VSVS: sign up for a class visit",
        "Hi {name},\n\n"
        "You haven't signed up for any VSVS class visits yet. Spots fill on a first-come basis, so the sooner "
        "you sign up the better your chances.\n\n"
        "Tip: sign up for every time slot you're free for, not just one — the matching system uses your full "
        "list to find you a seat, and only signing up for one section is the most common reason people don't "
        "get placed.\n\n"
        "Log in: {link}\n\n"
        "Questions? Just reply to this email.\n\n— VSVS",
        {"name": "student's name", "link": "sign-up site link"},
    ),
    "assignments": (
        "Email students about their class",
        "VSVS: your class assignment",
        "Hi {name},\n\n"
        "Here's the VSVS class you've been placed in. You'll go every week it meets:\n\n"
        "{class}\n\n"
        "{leader}\n\n"
        "See your schedule: {link}\n\n"
        "Questions? Just reply to this email.\n\n— VSVS",
        {
            "name": "student's name",
            "class": "their class: name, school, time and every date",
            "leader": "a line saying they're the team leader (blank if not)",
            "link": "student site link",
        },
    ),
    "teacher_dates": (
        "Email teachers their class dates to confirm",
        "VSVS: please confirm your class date(s)",
        "Hi {name},\n\n"
        "Please double-check the date(s) and time(s) on file for your VSVS class section(s):\n\n"
        "{classes}\n\n"
        "Log in at {link} with {email} to confirm or correct these before volunteers are assigned.\n\n"
        "— VSVS",
        {
            "name": "teacher's name",
            "classes": "their open classes with dates",
            "email": "the email they log in with",
            "link": "teacher site link",
        },
    ),
    "teacher_passcode": (
        "Email passcodes to teachers who haven't activated",
        "VSVS: activate your teacher account",
        "Hi {name},\n\n"
        "VSVS has a teacher account waiting for you at {school}. Use this passcode to activate it:\n\n"
        "Passcode: {passcode}\n\n"
        "1. Go to {link}\n"
        "2. Register with this email address ({email}) and the passcode above\n"
        "3. Set your own password, then add or confirm your class date(s) and times\n\n"
        "Questions? Just reply to this email.\n\n— VSVS",
        {
            "name": "teacher's name",
            "school": "their school",
            "passcode": "a new passcode, generated when sent",
            "email": "their email",
            "link": "teacher site link",
        },
    ),
    "classes_closed": (
        "Email teachers about closed classes",
        "VSVS: update on your class visits",
        "Hi {name},\n\n"
        "Thank you for signing up for VSVS this semester. Unfortunately, we didn't get enough volunteer sign-ups "
        "to staff every class, so we've had to close the following class(es) for this semester:\n\n"
        "{classes}\n\n"
        "We're sorry for the inconvenience. Any of your other classes that aren't listed above are still on, "
        "and you can check them at {link}.\n\n"
        "Questions? Just reply to this email.\n\n— VSVS",
        {"name": "teacher's name", "classes": "their classes closed for low volume", "link": "teacher site link"},
    ),
    "teacher_broadcast": (
        "Email all teachers",
        "",
        "Hi {name},\n\n\n\n— VSVS",
        {"name": "teacher's name", "link": "teacher site link"},
    ),
}


def template(db: Session, key: str) -> tuple[str, str, bool]:
    """(subject, body, is_default) — the saved version, else the default."""
    row = db.get(EmailTemplate, key)
    if row:
        return row.subject, row.body, False
    _, subject, body, _ = DEFAULT_TEMPLATES[key]
    return subject, body, True


def render(body: str, values: dict[str, str]) -> tuple[str, str]:
    """Plain-text and HTML parts of a template body. Placeholders are
    substituted literally, so stray braces in the text are harmless; a
    placeholder whose value is blank leaves no empty paragraph behind."""
    text = body
    for k, v in values.items():
        text = text.replace("{" + k + "}", v)
    text = "\n\n".join(p for p in text.split("\n\n") if p.strip())
    esc = html_lib.escape(body)
    for k, v in values.items():
        if k == "link":
            v_html = f"<a href='{html_lib.escape(v)}'>{html_lib.escape(v)}</a>"
        else:
            v_html = html_lib.escape(v)
        esc = esc.replace("{" + k + "}", v_html)
    html = "".join(f"<p>{p.replace(chr(10), '<br>')}</p>" for p in esc.split("\n\n") if p.strip())
    return text, html


@dataclass
class Recipient:
    id: int
    name: str
    email: str
    values: dict[str, str]
    note: str = ""
    # Runs just before sending (e.g. issue a passcode); returns extra values.
    prepare: object = field(default=None, repr=False)


def _class_block(visits: list[ClassSection]) -> str:
    visits = sorted(visits, key=lambda s: s.day)
    a = visits[0]
    lines = [a.name, f"School: {a.school}"]
    if a.location and a.location != a.school:
        lines.append(f"Where: {a.location}")
    lines.append(f"When: {a.day:%A}s, {a.start_time:%-I:%M %p}–{a.end_time:%-I:%M %p}")
    lines.append("Dates: " + ", ".join(f"{s.day:%b %-d}" for s in visits))
    return "\n".join(lines)


def _upcoming_classes(db: Session, teacher_id: int, excluded: bool, reason: str | None = None) -> list[list[ClassSection]]:
    today = datetime.now().date()
    q = db.query(ClassSection).filter(
        ClassSection.teacher_id == teacher_id, ClassSection.day >= today,
        ClassSection.excluded.is_(excluded), ClassSection.is_candidate.is_(False),
    )
    if reason:
        q = q.filter(ClassSection.excluded_reason == reason)
    classes: dict[tuple, list[ClassSection]] = {}
    for s in q.order_by(ClassSection.day, ClassSection.start_time):
        classes.setdefault(series_key(s), []).append(s)
    return sorted(classes.values(), key=lambda v: (v[0].start_time, v[0].name))


def _class_line(visits: list[ClassSection]) -> str:
    a, b = visits[0], visits[-1]
    hours = f"{a.start_time:%-I:%M}–{a.end_time:%-I:%M %p}"
    if a.day == b.day:
        return f"- {a.name} ({a.day:%A, %b %-d}, {hours})"
    return f"- {a.name} ({a.day:%A}s {hours}: " + ", ".join(f"{s.day:%b %-d}" for s in visits) + ")"


def recipients(db: Session, key: str) -> list[Recipient]:
    """Everyone this campaign goes to by default, with their placeholder values."""
    today = datetime.now().date()
    if key == "signup_reminder":
        signed = {su.student_id for su in db.query(Signup)}
        return [
            Recipient(u.id, u.name, u.email, {"name": u.name, "link": FRONTEND_URL})
            for u in db.query(User).filter(User.role == Role.student).order_by(User.name)
            if u.id not in signed
        ]
    if key == "assignments":
        seats: dict[int, list[ClassSection]] = {}
        for su in db.query(Signup).filter(Signup.status == SignupStatus.assigned):
            if su.section.day >= today and not su.section.excluded:
                seats.setdefault(su.student_id, []).append(su.section)
        out = []
        for u in db.query(User).filter(User.id.in_(list(seats))).order_by(User.name):
            visits = seats[u.id]
            leads = any(s.team_leader_id == u.id for s in visits)
            out.append(Recipient(u.id, u.name, u.email, {
                "name": u.name,
                "class": _class_block(visits),
                "leader": "You're the team leader for this class." if leads else "",
                "link": FRONTEND_URL,
            }, note=visits[0].name + (" · team leader" if leads else "")))
        return out
    if key in ("teacher_dates", "teacher_passcode", "teacher_broadcast"):
        auths = (
            db.query(TeacherAuthorization).filter(TeacherAuthorization.active.is_(True))
            .order_by(TeacherAuthorization.name).all()
        )
        out = []
        for a in auths:
            if key == "teacher_broadcast":
                out.append(Recipient(a.id, a.name, a.email, {"name": a.name, "link": TEACHER_URL}))
            elif key == "teacher_dates" and a.activated_user_id:
                classes = _upcoming_classes(db, a.activated_user_id, excluded=False)
                listing = "\n".join(_class_line(v) for v in classes) or "(no class dates on file yet)"
                user = a.activated_user
                out.append(Recipient(a.id, a.name, user.email, {
                    "name": a.name, "classes": listing, "email": user.email, "link": TEACHER_URL,
                }, note=f"{len(classes)} class(es)"))
            elif key == "teacher_passcode" and not a.activated_user_id:
                def issue(a=a):
                    passcode = secrets.token_hex(3).upper()
                    a.passcode_hash = hash_password(passcode)
                    db.commit()
                    return {"passcode": passcode}
                out.append(Recipient(a.id, a.name, a.email, {
                    "name": a.name, "school": a.school or "your school", "email": a.email,
                    "passcode": "(new passcode, generated when sent)", "link": TEACHER_URL,
                }, note="gets a new passcode", prepare=issue))
        return out
    if key == "classes_closed":
        out = []
        for t in db.query(User).filter(User.role == Role.teacher).order_by(User.name):
            classes = _upcoming_classes(db, t.id, excluded=True, reason="low_volume")
            if classes:
                out.append(Recipient(t.id, t.name, t.email, {
                    "name": t.name, "classes": "\n".join(_class_line(v) for v in classes), "link": TEACHER_URL,
                }, note=f"{len(classes)} closed class(es)"))
        return out
    raise KeyError(key)

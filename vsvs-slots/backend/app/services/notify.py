"""Student emails: welcome, sign-up confirmation, and assignment changes.

Messages are composed on the request thread (plain strings, no DB objects)
and sent from a background thread, so a slow or failing SMTP server never
delays or breaks a sign-up. Failures are logged and dropped. With SMTP
unconfigured (local dev) everything here is a no-op.
"""

import logging
import threading
from dataclasses import dataclass
from html import escape

from sqlalchemy.orm import Session

from ..config import FRONTEND_URL
from ..models import ClassSection, Signup, SignupStatus, User
from . import mailer

log = logging.getLogger(__name__)

Message = tuple[str, str, str, str]  # to, subject, text, html


@dataclass(frozen=True)
class Slot:
    """Snapshot of a section, so an email can still describe one that was
    deleted or changed since."""

    section_id: int
    name: str
    school: str
    location: str
    when: str

    @classmethod
    def of(cls, s: ClassSection) -> "Slot":
        return cls(
            section_id=s.id,
            name=s.name,
            school=s.school,
            location=s.location,
            when=f"{s.day:%A, %B %-d}, {s.start_time:%-I:%M %p}–{s.end_time:%-I:%M %p}",
        )

    def lines(self) -> list[str]:
        out = [self.name, f"School: {self.school}", f"When: {self.when}"]
        if self.location and self.location != self.school:
            out.append(f"Where: {self.location}")
        return out


def seat_map(db: Session, student_ids=None) -> dict[int, Slot]:
    """student id -> the section they currently hold a seat in."""
    q = db.query(Signup).filter(Signup.status == SignupStatus.assigned)
    if student_ids is not None:
        q = q.filter(Signup.student_id.in_(list(student_ids)))
    return {su.student_id: Slot.of(su.section) for su in q.all()}


def _compose(user: User, subject: str, paragraphs: list[str], slots: list[Slot] | None = None, note: str = "") -> Message:
    url = f"{FRONTEND_URL}/"
    text = f"Hi {user.name},\n\n" + "\n\n".join(paragraphs)
    html = f"<p>Hi {escape(user.name)},</p>" + "".join(f"<p>{escape(p)}</p>" for p in paragraphs)
    for slot in slots or []:
        text += "\n\n" + "\n".join(f"  {l}" for l in slot.lines())
        html += "<ul>" + "".join(f"<li>{escape(l)}</li>" for l in slot.lines()) + "</ul>"
    if note:
        text += f"\n\n{note}"
        html += f"<p>{escape(note)}</p>"
    text += f"\n\nSee or change your sign-ups: {url}\n\n— VSVS"
    html += f"<p>See or change your sign-ups: <a href='{url}'>{url}</a></p><p>— VSVS</p>"
    return user.email, subject, text, html


def dispatch(messages: list[Message]) -> None:
    if not messages or not mailer.configured():
        return

    def worker():
        for to, subject, text, html in messages:
            try:
                mailer.send_email(to, subject, text, html)
            except Exception:
                log.exception("VSVS email to %s failed (%s)", to, subject)

    threading.Thread(target=worker, daemon=True).start()


def welcome(user: User) -> Message:
    return _compose(user, "Welcome to VSVS", [
        "Your VSVS volunteer account is ready.",
        "Next: connect your calendar or set your availability, then request the class sections you'd like. "
        "You'll get an email whenever you're assigned a seat or your assignment changes.",
    ])


def signup_confirmation(user: User, requested: Slot, status: SignupStatus, seat: Slot | None, series_weeks: int = 1) -> Message:
    weekly_note = f" This request covers all {series_weeks} weekly visits of this class — you're in for the whole run, not just this date." if series_weeks > 1 else ""
    if status == SignupStatus.assigned:
        return _compose(user, "VSVS: you're signed up", [f"You have a seat in this section:{weekly_note}"], [requested])
    paras = [f"Your request for this section is on the waitlist. We'll email you if a seat opens up:{weekly_note}"]
    slots = [requested]
    if seat:
        paras.append("You still hold a seat here:")
        slots.append(seat)
    return _compose(user, "VSVS: you're on the waitlist", paras, slots)


def assignment_changes(
    db: Session, before: dict[int, Slot], after: dict[int, int | None], skip=frozenset()
) -> list[Message]:
    """Messages for every student whose seat differs between `before` and
    `after` (student id -> section id or None). `before` may be missing a
    student (they had no seat)."""
    changed = [
        sid
        for sid in set(before) | set(after)
        if sid not in skip and (before[sid].section_id if sid in before else None) != after.get(sid)
    ]
    if not changed:
        return []
    users = {u.id: u for u in db.query(User).filter(User.id.in_(changed)).all()}
    new_ids = {after[sid] for sid in changed if after.get(sid) is not None}
    new_slots = {s.id: Slot.of(s) for s in db.query(ClassSection).filter(ClassSection.id.in_(new_ids)).all()} if new_ids else {}
    out: list[Message] = []
    for sid in changed:
        user, old, new = users.get(sid), before.get(sid), new_slots.get(after.get(sid))
        if not user:
            continue
        if new and old:
            out.append(_compose(user, "VSVS: your section changed",
                                ["To make the schedule work, you've been moved. Your new section:"], [new],
                                note=f"You were previously in: {old.name}, {old.when}."))
        elif new:
            out.append(_compose(user, "VSVS: you have a seat", ["You've been assigned a seat in this section:"], [new]))
        elif old:
            out.append(_compose(user, "VSVS: you're no longer assigned",
                                ["You no longer have a seat in this section. You may be placed elsewhere as things change:"], [old]))
    return out


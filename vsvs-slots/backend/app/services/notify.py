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
        "Requests go on a waitlist; control reviews everyone's requests together and emails you once seats are decided.",
    ])


def signup_confirmation(user: User, requested: Slot, series_weeks: int = 1) -> Message:
    """Sent right after a student requests a section. Nothing is assigned
    yet at this point — matching only runs when control decides to — so
    this is always a waitlist confirmation, never a seat."""
    weekly_note = f" This request covers all {series_weeks} weekly visits of this class — you're in for the whole run, not just this date." if series_weeks > 1 else ""
    paras = [f"Your request for this section is on the waitlist. We'll email you once seats are decided.{weekly_note}"]
    return _compose(user, "VSVS: request received", paras, [requested])


def current_assignment(user: User, seat: Slot | None) -> Message:
    """Control-triggered, on demand (see /control/students/email/assignments)
    — tells a student their section as it stands right now. Not sent
    automatically by matching."""
    if seat:
        return _compose(user, "VSVS: your section", ["Here's your VSVS section:"], [seat])
    return _compose(user, "VSVS: your section", ["You don't currently hold a seat in any section. You're on the waitlist and will be emailed if that changes."])


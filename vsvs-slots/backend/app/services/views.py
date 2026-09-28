"""Build API views of sections for the two audiences.

Students get counts and their own status — never other students' names or
emails. Control and teachers get the full roster.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Availability, BusyBlock, ClassSection, Role, SignupStatus, User
from ..schemas import PersonOut, SectionDetailOut, SectionOut, SignupDetailOut
from .matching import student_free_for


def student_context(db: Session, user: User):
    """(free windows, busy blocks) for a student; empty for other roles."""
    if user.role != Role.student:
        return [], []
    avail = db.query(Availability).filter(Availability.volunteer_id == user.id).all()
    busy = db.query(BusyBlock).filter(BusyBlock.volunteer_id == user.id).all()
    return avail, busy


def _fmt_conflict(b: BusyBlock) -> str:
    when = f"{b.start:%a %b %-d}, {b.start:%-I:%M %p}–{b.end:%-I:%M %p}"
    return f"{b.title} ({when})" if b.title else when


def section_out(section: ClassSection, viewer: User, avail: list[Availability], busy: list[BusyBlock]) -> SectionOut:
    out = SectionOut(
        id=section.id,
        school=section.school,
        name=section.name,
        location=section.location,
        notes=section.notes,
        teacher_name=section.teacher.name,
        day=section.day,
        start_time=section.start_time,
        end_time=section.end_time,
        capacity=section.capacity,
        assigned_count=section.assigned_count,
        waitlist_count=section.waitlist_count,
        open_spots=section.open_spots,
        team_leader_name=section.team_leader.name if section.team_leader else None,
    )
    if viewer.role != Role.student:
        return out

    mine = next((s for s in section.signups if s.student_id == viewer.id), None)
    out.my_status = mine.status if mine else None
    out.i_am_team_leader = section.team_leader_id == viewer.id

    has_calendar = bool(avail) or bool(busy) or viewer.calendar_updated_at is not None
    start, end = section.start_dt, section.end_dt
    out.conflicts = [_fmt_conflict(b) for b in busy if b.start < end and b.end > start]
    if not has_calendar:
        out.availability = "unknown"
    elif student_free_for(avail, section) and not out.conflicts:
        out.availability = "available"
    else:
        out.availability = "conflict"

    if out.my_status == SignupStatus.assigned:
        out.status = "assigned"
    elif out.my_status == SignupStatus.waitlisted:
        out.status = "waitlisted"
    elif out.availability == "conflict":
        out.status = "conflict"
    elif section.open_spots == 0:
        out.status = "full"
    elif out.availability == "unknown":
        out.status = "unknown"
    else:
        out.status = "available"
    return out


def _signup_detail(su) -> SignupDetailOut:
    return SignupDetailOut(
        id=su.id,
        status=su.status,
        locked=su.locked,
        created_at=su.created_at,
        student=PersonOut.model_validate(su.student),
    )


def section_detail_out(section: ClassSection) -> SectionDetailOut:
    assigned = sorted(section.assigned_signups, key=lambda s: s.student.name.lower())
    waitlist = sorted(section.waitlisted_signups, key=lambda s: s.created_at)
    if section.assigned_count >= section.capacity:
        fill = "filled"
    elif section.assigned_count == 0:
        fill = "empty"
    else:
        fill = "needs"
    return SectionDetailOut(
        id=section.id,
        school=section.school,
        name=section.name,
        location=section.location,
        notes=section.notes,
        teacher=PersonOut.model_validate(section.teacher),
        day=section.day,
        start_time=section.start_time,
        end_time=section.end_time,
        capacity=section.capacity,
        min_size=section.min_size,
        assigned_count=section.assigned_count,
        waitlist_count=section.waitlist_count,
        open_spots=section.open_spots,
        team_leader=PersonOut.model_validate(section.team_leader) if section.team_leader else None,
        assigned=[_signup_detail(s) for s in assigned],
        waitlist=[_signup_detail(s) for s in waitlist],
        fill_status=fill,
        excluded=section.excluded,
        excluded_reason=section.excluded_reason,
    )


def count_available(db: Session, user: User, avail=None, busy=None) -> tuple[int, int]:
    """(opportunities the student is free for, total upcoming opportunities)."""
    if avail is None:
        avail, busy = student_context(db, user)
    today = datetime.now().date()
    sections = db.query(ClassSection).filter(ClassSection.day >= today).all()
    free = sum(1 for s in sections if section_out(s, user, avail, busy).availability == "available")
    return free, len(sections)

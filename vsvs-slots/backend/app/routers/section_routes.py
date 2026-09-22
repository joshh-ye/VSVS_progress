from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import current_user, require_role
from ..database import get_db
from ..models import ClassSection, Role, Signup, SignupStatus, User
from ..schemas import SectionDetailOut, SectionIn, SectionOut
from ..services import notify
from ..services.matching import run_matching
from ..services.views import section_detail_out, section_out, student_context

router = APIRouter(prefix="/sections", tags=["sections"])


def _ordered(db: Session):
    return db.query(ClassSection).order_by(ClassSection.day, ClassSection.start_time, ClassSection.school, ClassSection.name)


def _series(db: Session, section: ClassSection) -> list[ClassSection]:
    """Every still-upcoming weekly instance of the same recurring class (same
    teacher + name), including `section` itself. This is how a teacher's
    class is grouped across its multi-week run — see import_schedule.py."""
    return (
        db.query(ClassSection)
        .filter(
            ClassSection.teacher_id == section.teacher_id,
            ClassSection.name == section.name,
            ClassSection.day >= datetime.now().date(),
        )
        .order_by(ClassSection.day)
        .all()
    )


@router.get("", response_model=list[SectionOut])
def list_sections(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """All sections. Students get their own availability/status per section."""
    avail, busy = student_context(db, user)
    return [section_out(s, user, avail, busy) for s in _ordered(db).all()]


@router.get("/mine", response_model=list[SectionDetailOut])
def my_sections(user: User = Depends(require_role(Role.teacher)), db: Session = Depends(get_db)):
    """Teacher view of their own sections, with rosters."""
    return [section_detail_out(s) for s in _ordered(db).filter(ClassSection.teacher_id == user.id).all()]


@router.post("", response_model=SectionDetailOut)
def create_section(
    body: SectionIn,
    user: User = Depends(require_role(Role.teacher)),
    db: Session = Depends(get_db),
):
    if body.end_time <= body.start_time:
        raise HTTPException(422, "End time must be after start time.")
    section = ClassSection(teacher_id=user.id, **body.model_dump())
    db.add(section)
    db.commit()
    db.refresh(section)
    return section_detail_out(section)


@router.put("/{section_id}", response_model=SectionDetailOut)
def update_section(
    section_id: int,
    body: SectionIn,
    user: User = Depends(require_role(Role.teacher, Role.control)),
    db: Session = Depends(get_db),
):
    if body.end_time <= body.start_time:
        raise HTTPException(422, "End time must be after start time.")
    section = db.get(ClassSection, section_id)
    if not section:
        raise HTTPException(404, "No such section")
    if user.role == Role.teacher and section.teacher_id != user.id:
        raise HTTPException(403, "You can only edit your own sections.")
    time_shifted = (body.day, body.start_time, body.end_time) != (section.day, section.start_time, section.end_time)
    seats_before = notify.seat_map(db)
    for field, value in body.model_dump().items():
        setattr(section, field, value)
    if time_shifted:
        # A rescheduled date/time keeps its existing roster: lock the current
        # assignments so the matcher can't drop someone who no longer looks
        # free for the new slot.
        for su in section.signups:
            if su.status == SignupStatus.assigned:
                su.locked = True
    db.commit()
    run_matching(db, seats_before)  # capacity changes can still move who fits
    db.refresh(section)
    return section_detail_out(section)


@router.delete("/{section_id}", status_code=204)
def delete_section(
    section_id: int,
    user: User = Depends(require_role(Role.teacher, Role.control)),
    db: Session = Depends(get_db),
):
    section = db.get(ClassSection, section_id)
    if not section:
        raise HTTPException(404, "No such section")
    if user.role == Role.teacher and section.teacher_id != user.id:
        raise HTTPException(403, "You can only delete your own sections.")
    had_assigned = section.assigned_count > 0
    seats_before = notify.seat_map(db)
    db.delete(section)
    db.commit()
    if had_assigned:
        run_matching(db, seats_before)  # displaced students may fit elsewhere


@router.post("/{section_id}/signup", response_model=SectionOut)
def signup(
    section_id: int,
    user: User = Depends(require_role(Role.student)),
    db: Session = Depends(get_db),
):
    section = db.get(ClassSection, section_id)
    if not section:
        raise HTTPException(404, "No such section")
    if section.day < datetime.now().date():
        raise HTTPException(422, "This section has already happened.")
    if any(s.student_id == user.id for s in section.signups):
        raise HTTPException(409, "You already requested this section.")
    # A sign-up requests the whole weekly series this date belongs to, not
    # just this one visit: a class meets every week, and its roster should
    # be the same person each week rather than re-decided week to week. The
    # matching engine still decides who gets each individual week's seat —
    # a student who already has a seat keeps it and this becomes a
    # waitlisted backup; if a week is full, someone assigned there may be
    # moved to another section they are free for, freeing that seat.
    series = _series(db, section)
    for s in series:
        if not any(su.student_id == user.id for su in s.signups):
            db.add(Signup(section_id=s.id, student_id=user.id, status=SignupStatus.waitlisted))
    db.commit()
    run_matching(db, notify_skip={user.id})  # the confirmation below covers this student
    db.expire_all()
    section = db.get(ClassSection, section_id)
    su = next(s for s in section.signups if s.student_id == user.id)
    seat = notify.seat_map(db, [user.id]).get(user.id)
    notify.dispatch([notify.signup_confirmation(user, notify.Slot.of(section), su.status, seat, len(series))])
    avail, busy = student_context(db, user)
    return section_out(section, user, avail, busy)


@router.delete("/{section_id}/signup", status_code=204)
def cancel_signup(
    section_id: int,
    user: User = Depends(require_role(Role.student)),
    db: Session = Depends(get_db),
):
    su = db.query(Signup).filter(Signup.section_id == section_id, Signup.student_id == user.id).first()
    if not su:
        raise HTTPException(404, "You haven't requested this section.")
    # Cancelling drops the whole weekly series (see _series / the fan-out in
    # signup), not just this one visit — the sign-up was for the recurring
    # class, so leaving it means leaving all of it.
    series_signups = (
        db.query(Signup)
        .join(ClassSection, Signup.section_id == ClassSection.id)
        .filter(
            Signup.student_id == user.id,
            ClassSection.teacher_id == su.section.teacher_id,
            ClassSection.name == su.section.name,
            ClassSection.day >= datetime.now().date(),
        )
        .all()
    )
    freed_seat = any(s.status == SignupStatus.assigned for s in series_signups)
    for s in series_signups:
        if s.section.team_leader_id == user.id:
            s.section.team_leader_id = None
        db.delete(s)
    db.commit()
    if freed_seat:
        run_matching(db)

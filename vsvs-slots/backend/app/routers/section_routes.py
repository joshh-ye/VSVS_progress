from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import current_user, require_role
from ..config import MAKEUP_WEEK_END, MAKEUP_WEEK_START
from ..database import get_db
from ..models import ClassSection, Role, ScheduleSkip, Signup, SignupStatus, User
from ..schemas import SectionDetailOut, SectionIn, SectionOut
from ..services import notify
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


@router.get("/makeup-week")
def makeup_week(user: User = Depends(require_role(Role.teacher, Role.control))):
    return {"start": MAKEUP_WEEK_START, "end": MAKEUP_WEEK_END}


@router.get("/mine", response_model=list[SectionDetailOut])
def my_sections(user: User = Depends(require_role(Role.teacher)), db: Session = Depends(get_db)):
    """Teacher view of their own sections, with rosters."""
    return [section_detail_out(s) for s in _ordered(db).filter(ClassSection.teacher_id == user.id).all()]


def _same_day_clash(db: Session, teacher_id: int, name: str, day, exclude_id: int | None = None) -> bool:
    """Would this make a class meet twice on one day? A weekly class is its
    teacher + name (see _series), so that name may appear once per day."""
    q = db.query(ClassSection).filter(
        ClassSection.teacher_id == teacher_id, ClassSection.name == name, ClassSection.day == day,
        ClassSection.is_candidate.is_(False),
    )
    if exclude_id is not None:
        q = q.filter(ClassSection.id != exclude_id)
    return db.query(q.exists()).scalar()


def _matching_class(db: Session, teacher_id: int, body: SectionIn) -> ClassSection | None:
    """An upcoming visit of one of this teacher's weekly classes held on the
    same weekday at the same time — a new section there is another week of
    that class, not a new class."""
    today = datetime.now().date()
    for s in (
        db.query(ClassSection)
        .filter(
            ClassSection.teacher_id == teacher_id, ClassSection.start_time == body.start_time,
            ClassSection.end_time == body.end_time, ClassSection.is_candidate.is_(False),
            ClassSection.day >= today,
        )
        .order_by(ClassSection.day)
    ):
        if s.day.weekday() == body.day.weekday():
            return s
    return None


@router.post("", response_model=SectionDetailOut)
def create_section(
    body: SectionIn,
    user: User = Depends(require_role(Role.teacher)),
    db: Session = Depends(get_db),
):
    if body.end_time <= body.start_time:
        raise HTTPException(422, "End time must be after start time.")
    fields = body.model_dump()
    same = _matching_class(db, user.id, body)
    if same is not None:
        # Join the existing class: same name (so it's grouped with it), its
        # excluded state, and its current roster, so its students are
        # booked on this week too.
        fields.update(name=same.name, school=same.school, location=same.location or fields["location"])
    if _same_day_clash(db, user.id, fields["name"], body.day):
        raise HTTPException(409, f"“{fields['name']}” already meets on {body.day:%b %-d}. Edit that visit instead of adding another.")
    section = ClassSection(teacher_id=user.id, **fields)
    if same is not None:
        section.excluded, section.excluded_reason = same.excluded, same.excluded_reason
        section.team_leader_id = same.team_leader_id
        db.add(section)
        db.flush()
        for su in same.signups:
            db.add(Signup(section_id=section.id, student_id=su.student_id, status=su.status,
                          locked=su.locked, assigned_by=su.assigned_by))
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
    if _same_day_clash(db, section.teacher_id, body.name, body.day, exclude_id=section.id):
        raise HTTPException(409, f"“{body.name}” already meets on {body.day:%b %-d}. Pick a different date.")
    for field, value in body.model_dump().items():
        setattr(section, field, value)
    db.commit()
    db.refresh(section)
    return section_detail_out(section)


@router.post("/{section_id}/skip", response_model=SectionDetailOut)
def skip_week(
    section_id: int,
    user: User = Depends(require_role(Role.teacher, Role.control)),
    db: Session = Depends(get_db),
):
    """Cancel this one week's visit for a break — the class simply doesn't
    meet that week. Every later week in the series shifts one slot earlier
    to close the gap, and the freed-up week at the end of the run moves into
    the single program-wide makeup week (same weekday as the series), so the
    series keeps the same total number of visits and every roster (already
    identical across weeks) carries over untouched.

    There's only one makeup week, so a class can only do this once: if any
    of its weeks already landed there, this is refused."""
    section = db.get(ClassSection, section_id)
    if not section:
        raise HTTPException(404, "No such section")
    if user.role == Role.teacher and section.teacher_id != user.id:
        raise HTTPException(403, "You can only edit your own sections.")
    existing = (
        db.query(ScheduleSkip)
        .filter(ScheduleSkip.teacher_id == section.teacher_id, ScheduleSkip.name == section.name)
        .first()
    )
    if existing:
        raise HTTPException(422, "This class already used its makeup week — only one week can be skipped per class. Undo it first to redo.")
    series = _series(db, section)
    idx = next((i for i, s in enumerate(series) if s.id == section.id), None)
    if idx is None:
        raise HTTPException(422, "This section has already happened.")
    tail = series[idx:]
    weekday = tail[-1].day.weekday()
    makeup_day = next(
        (MAKEUP_WEEK_START + timedelta(days=n) for n in range((MAKEUP_WEEK_END - MAKEUP_WEEK_START).days + 1)
         if (MAKEUP_WEEK_START + timedelta(days=n)).weekday() == weekday),
        None,
    )
    if makeup_day is None or makeup_day <= tail[-1].day:
        raise HTTPException(422, "The makeup week doesn't include this class's weekday, or is not after its last scheduled visit.")
    snapshot = {str(s.id): s.day.isoformat() for s in tail}
    new_days = [s.day for s in tail[1:]] + [makeup_day]
    for s, new_day in zip(tail, new_days):
        s.day = new_day
    db.add(ScheduleSkip(teacher_id=section.teacher_id, name=section.name, snapshot=snapshot))
    db.commit()
    db.refresh(section)
    return section_detail_out(section)


@router.post("/{section_id}/unskip", response_model=SectionDetailOut)
def undo_skip_week(
    section_id: int,
    user: User = Depends(require_role(Role.teacher, Role.control)),
    db: Session = Depends(get_db),
):
    """Reverses the one active skip_week for this class, restoring every
    affected week's original date. Available once per skip."""
    section = db.get(ClassSection, section_id)
    if not section:
        raise HTTPException(404, "No such section")
    if user.role == Role.teacher and section.teacher_id != user.id:
        raise HTTPException(403, "You can only edit your own sections.")
    skip = (
        db.query(ScheduleSkip)
        .filter(ScheduleSkip.teacher_id == section.teacher_id, ScheduleSkip.name == section.name)
        .first()
    )
    if not skip:
        raise HTTPException(404, "This class has no skipped week to undo.")
    for sid, iso_day in skip.snapshot.items():
        row = db.get(ClassSection, int(sid))
        if row:
            row.day = date.fromisoformat(iso_day)
    db.delete(skip)
    db.commit()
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
    db.delete(section)
    db.commit()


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
    # be the same person each week rather than re-decided week to week.
    # Nothing is assigned here — every request lands on the waitlist and
    # stays there until control runs matching, so students are free to
    # waitlist as many sections as they like without an automatic seat grab.
    series = _series(db, section)
    for s in series:
        if not any(su.student_id == user.id for su in s.signups):
            db.add(Signup(section_id=s.id, student_id=user.id, status=SignupStatus.waitlisted))
    db.commit()
    notify.dispatch([notify.signup_confirmation(user, notify.Slot.of(section), len(series))])
    db.expire_all()
    section = db.get(ClassSection, section_id)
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
    for s in series_signups:
        if s.section.team_leader_id == user.id:
            s.section.team_leader_id = None
        db.delete(s)
    db.commit()

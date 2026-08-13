from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from datetime import datetime

from ..auth import current_user, require_role
from ..database import get_db
from ..models import Availability, BusyBlock, Role, Signup, SignupStatus, Slot, User
from ..schemas import ReshuffleReport, SlotIn, SlotOut
from ..services.matching import reshuffle, volunteer_free_for

router = APIRouter(prefix="/slots", tags=["slots"])


def slot_out(
    slot: Slot, viewer: User, avail: list[Availability], busy: list[BusyBlock] = ()
) -> SlotOut:
    out = SlotOut.model_validate(slot)
    if viewer.role == Role.volunteer:
        out.volunteer_is_free = volunteer_free_for(avail, slot)
        mine = next((s for s in slot.signups if s.volunteer_id == viewer.id), None)
        out.my_status = mine.status if mine else None
        # Name the calendar events that overlap this slot, so the UI can say
        # exactly why it conflicts, not just that it does.
        start = datetime.combine(slot.day, slot.start_time)
        end = datetime.combine(slot.day, slot.end_time)
        out.conflicts = [
            f"busy {b.start:%a %b %-d %H:%M}–{b.end:%H:%M}"
            for b in busy
            if b.start < end and b.end > start
        ]
    return out


def _volunteer_context(db: Session, user: User):
    if user.role != Role.volunteer:
        return [], []
    avail = db.query(Availability).filter(Availability.volunteer_id == user.id).all()
    busy = db.query(BusyBlock).filter(BusyBlock.volunteer_id == user.id).all()
    return avail, busy


@router.get("", response_model=list[SlotOut])
def list_slots(user: User = Depends(current_user), db: Session = Depends(get_db)):
    slots = db.query(Slot).order_by(Slot.day, Slot.start_time).all()
    avail, busy = _volunteer_context(db, user)
    return [slot_out(s, user, avail, busy) for s in slots]


@router.post("", response_model=SlotOut)
def create_slot(
    body: SlotIn,
    user: User = Depends(require_role(Role.teacher)),
    db: Session = Depends(get_db),
):
    if body.end_time <= body.start_time:
        raise HTTPException(422, "end_time must be after start_time")
    slot = Slot(teacher_id=user.id, **body.model_dump())
    db.add(slot)
    db.commit()
    db.refresh(slot)
    return slot_out(slot, user, [])


@router.delete("/{slot_id}", status_code=204)
def delete_slot(
    slot_id: int,
    user: User = Depends(require_role(Role.teacher)),
    db: Session = Depends(get_db),
):
    slot = db.get(Slot, slot_id)
    if not slot:
        raise HTTPException(404, "No such slot")
    if slot.teacher_id != user.id:
        raise HTTPException(403, "Not your slot")
    db.delete(slot)
    db.commit()


@router.post("/{slot_id}/signup", response_model=SlotOut)
def signup(
    slot_id: int,
    user: User = Depends(require_role(Role.volunteer)),
    db: Session = Depends(get_db),
):
    slot = db.get(Slot, slot_id)
    if not slot:
        raise HTTPException(404, "No such slot")
    if any(s.volunteer_id == user.id for s in slot.signups):
        raise HTTPException(409, "Already signed up")
    status = (
        SignupStatus.confirmed
        if slot.confirmed_count < slot.capacity
        else SignupStatus.waitlisted
    )
    db.add(Signup(slot_id=slot_id, volunteer_id=user.id, status=status))
    db.commit()
    # A new waitlist entry is the trigger for reshuffling: someone confirmed
    # here may fit another open slot, freeing this seat.
    if status == SignupStatus.waitlisted:
        reshuffle(db)
    db.refresh(slot)
    avail, busy = _volunteer_context(db, user)
    return slot_out(slot, user, avail, busy)


@router.delete("/{slot_id}/signup", status_code=204)
def cancel_signup(
    slot_id: int,
    user: User = Depends(require_role(Role.volunteer)),
    db: Session = Depends(get_db),
):
    su = (
        db.query(Signup)
        .filter(Signup.slot_id == slot_id, Signup.volunteer_id == user.id)
        .first()
    )
    if not su:
        raise HTTPException(404, "Not signed up")
    freed_seat = su.status == SignupStatus.confirmed
    db.delete(su)
    db.commit()
    if freed_seat:
        reshuffle(db)


@router.post("/reshuffle", response_model=ReshuffleReport)
def reshuffle_now(
    user: User = Depends(require_role(Role.teacher)), db: Session = Depends(get_db)
):
    return reshuffle(db)

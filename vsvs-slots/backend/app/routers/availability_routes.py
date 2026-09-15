from datetime import datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import require_role
from ..config import DAY_END_HOUR, DAY_START_HOUR, PROGRAM_DAYS
from ..database import get_db
from ..models import Availability, AvailabilitySource, BusyBlock, ClassSection, Role, User
from ..schemas import (
    AvailabilityIn,
    AvailabilityOut,
    AvailabilitySummaryOut,
    BusyBlocksIn,
    CalendarImportOut,
)
from ..services import google_cal
from ..services.ics import parse_ics
from ..services.views import count_available, student_context

router = APIRouter(prefix="/availability", tags=["availability"])

student_only = require_role(Role.student)


@router.get("", response_model=list[AvailabilityOut])
def list_availability(user: User = Depends(student_only), db: Session = Depends(get_db)):
    return db.query(Availability).filter(Availability.volunteer_id == user.id).order_by(Availability.start).all()


@router.get("/summary", response_model=AvailabilitySummaryOut)
def summary(user: User = Depends(student_only), db: Session = Depends(get_db)):
    avail, busy = student_context(db, user)
    free_n, total = count_available(db, user, avail, busy)
    return AvailabilitySummaryOut(
        calendar_updated_at=user.calendar_updated_at,
        calendar_source=user.calendar_source,
        availability_confirmed_at=user.availability_confirmed_at,
        busy_count=len(busy),
        free_count=len(avail),
        available_opportunities=free_n,
        total_opportunities=total,
        busy=sorted(busy, key=lambda b: b.start),
        free=sorted(avail, key=lambda a: a.start),
    )


def _touch_calendar(user: User, source: AvailabilitySource):
    """Any change to availability invalidates the student's confirmation."""
    user.calendar_updated_at = datetime.utcnow()
    user.calendar_source = source
    user.availability_confirmed_at = None


@router.post("", response_model=AvailabilityOut)
def add_availability(body: AvailabilityIn, user: User = Depends(student_only), db: Session = Depends(get_db)):
    """Manual correction: mark a window as free."""
    if body.end <= body.start:
        raise HTTPException(422, "End must be after start.")
    row = Availability(volunteer_id=user.id, start=body.start, end=body.end, source=AvailabilitySource.manual)
    db.add(row)
    _touch_calendar(user, AvailabilitySource.manual)
    db.commit()
    db.refresh(row)
    return row


@router.post("/busy", response_model=AvailabilityOut)
def add_busy(body: AvailabilityIn, user: User = Depends(student_only), db: Session = Depends(get_db)):
    """Manual correction: mark a window as busy. Free windows overlapping it
    are trimmed so matching never places the student there."""
    if body.end <= body.start:
        raise HTTPException(422, "End must be after start.")
    block = BusyBlock(volunteer_id=user.id, start=body.start, end=body.end, title="Marked busy")
    db.add(block)
    _carve_busy(db, user.id, body.start, body.end)
    _touch_calendar(user, AvailabilitySource.manual)
    db.commit()
    db.refresh(block)
    return AvailabilityOut(id=block.id, start=block.start, end=block.end, source=AvailabilitySource.manual)


def _carve_busy(db: Session, user_id: int, b_start: datetime, b_end: datetime):
    rows = (
        db.query(Availability)
        .filter(Availability.volunteer_id == user_id, Availability.start < b_end, Availability.end > b_start)
        .all()
    )
    for a in rows:
        left = (a.start, min(a.end, b_start))
        right = (max(a.start, b_end), a.end)
        db.delete(a)
        for s, e in (left, right):
            if e > s:
                db.add(Availability(volunteer_id=user_id, start=s, end=e, source=a.source))


@router.delete("/{avail_id}", status_code=204)
def delete_availability(avail_id: int, user: User = Depends(student_only), db: Session = Depends(get_db)):
    row = db.get(Availability, avail_id)
    if not row or row.volunteer_id != user.id:
        raise HTTPException(404, "No such window")
    db.delete(row)
    _touch_calendar(user, AvailabilitySource.manual)
    db.commit()


@router.delete("/busy/{block_id}", status_code=204)
def delete_busy(block_id: int, user: User = Depends(student_only), db: Session = Depends(get_db)):
    """Manual correction: this busy block is wrong — remove it and reopen
    the window as free."""
    block = db.get(BusyBlock, block_id)
    if not block or block.volunteer_id != user.id:
        raise HTTPException(404, "No such block")
    start, end = block.start, block.end
    db.delete(block)
    still_busy = (
        db.query(BusyBlock)
        .filter(BusyBlock.volunteer_id == user.id, BusyBlock.start < end, BusyBlock.end > start, BusyBlock.id != block_id)
        .all()
    )
    # Reopen the part of the window not covered by any other busy event.
    cursor = start
    for b in sorted(still_busy, key=lambda b: b.start):
        if b.start > cursor:
            db.add(Availability(volunteer_id=user.id, start=cursor, end=min(b.start, end), source=AvailabilitySource.manual))
        cursor = max(cursor, b.end)
    if cursor < end:
        db.add(Availability(volunteer_id=user.id, start=cursor, end=end, source=AvailabilitySource.manual))
    _touch_calendar(user, AvailabilitySource.manual)
    db.commit()


@router.post("/confirm")
def confirm(user: User = Depends(student_only), db: Session = Depends(get_db)):
    """The student has reviewed the derived availability and accepts it."""
    if user.calendar_updated_at is None:
        raise HTTPException(422, "Import your calendar first.")
    user.availability_confirmed_at = datetime.utcnow()
    db.commit()
    return {"availability_confirmed_at": user.availability_confirmed_at}


# --------------------------------------------------------------- imports


def program_range(db: Session) -> tuple[datetime, datetime]:
    """Window that calendar imports cover: today through the later of
    PROGRAM_DAYS from now or the last scheduled section."""
    today = datetime.now().date()
    start = datetime.combine(today, time(0, 0))
    end_day = today + timedelta(days=PROGRAM_DAYS)
    last = db.query(func.max(ClassSection.day)).scalar()
    if last and last > end_day:
        end_day = last
    return start, datetime.combine(end_day + timedelta(days=1), time(0, 0))


def _store_calendar(
    db: Session,
    user: User,
    range_start: datetime,
    range_end: datetime,
    busy: list[tuple],
    source: AvailabilitySource,
) -> int:
    """Replace the previous import: store busy blocks and invert them into
    free windows (limited to DAY_START–DAY_END each day)."""
    db.query(Availability).filter(
        Availability.volunteer_id == user.id,
        Availability.source.in_([AvailabilitySource.google, AvailabilitySource.ics]),
    ).delete(synchronize_session=False)
    db.query(BusyBlock).filter(BusyBlock.volunteer_id == user.id).delete(synchronize_session=False)

    # Merge overlapping busy intervals.
    merged: list[list] = []
    for item in sorted(busy):
        b_start, b_end = item[0], item[1]
        title = item[2] if len(item) > 2 else ""
        if merged and b_start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b_end)
            if title and title not in merged[-1][2]:
                merged[-1][2] = (merged[-1][2] + " / " + title).strip(" /")[:200]
        else:
            merged.append([b_start, b_end, title])
    for b_start, b_end, title in merged:
        db.add(BusyBlock(volunteer_id=user.id, start=b_start, end=b_end, title=title))

    rows = 0
    day = range_start.date()
    while datetime.combine(day, time(0, 0)) < range_end:
        day_start = datetime.combine(day, time(DAY_START_HOUR, 0))
        day_end = datetime.combine(day, time(DAY_END_HOUR, 0))
        cursor = day_start
        for b_start, b_end, _ in merged:
            if b_end <= day_start or b_start >= day_end:
                continue
            if b_start > cursor:
                db.add(Availability(volunteer_id=user.id, start=cursor, end=min(b_start, day_end), source=source))
                rows += 1
            cursor = max(cursor, b_end)
        if cursor < day_end:
            db.add(Availability(volunteer_id=user.id, start=cursor, end=day_end, source=source))
            rows += 1
        day += timedelta(days=1)

    _touch_calendar(user, source)
    db.commit()
    return rows


def _import_result(db: Session, user: User, events: int, busy_n: int, rows: int, r0, r1) -> CalendarImportOut:
    free_n, _ = count_available(db, user)
    return CalendarImportOut(
        events_parsed=events,
        busy_blocks=busy_n,
        free_windows_created=rows,
        range_start=r0,
        range_end=r1,
        calendar_updated_at=user.calendar_updated_at,
        available_opportunities=free_n,
    )


@router.post("/ics-upload", response_model=CalendarImportOut)
async def ics_upload(file: UploadFile, user: User = Depends(student_only), db: Session = Depends(get_db)):
    """Upload a .ics export of your calendar; events are treated as busy and
    the gaps within the program window become free windows."""
    raw = await file.read()
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(413, "That file is too large (10 MB limit).")
    text = raw.decode("utf-8", errors="ignore")
    if "BEGIN:VCALENDAR" not in text:
        raise HTTPException(422, "That doesn't look like a calendar (.ics) file.")
    r0, r1 = program_range(db)
    try:
        events = parse_ics(text, r0, r1)
    except Exception:
        raise HTTPException(422, "We couldn't read that calendar file. Try exporting it again.")
    if not events:
        raise HTTPException(
            422,
            f"No events found between {r0:%b %-d} and {r1:%b %-d, %Y}. "
            "Make sure your export covers the VSVS program dates.",
        )
    rows = _store_calendar(db, user, r0, r1, events, AvailabilitySource.ics)
    busy_n = db.query(BusyBlock).filter(BusyBlock.volunteer_id == user.id).count()
    return _import_result(db, user, len(events), busy_n, rows, r0, r1)


@router.post("/google-live-sync", response_model=CalendarImportOut)
def google_live_sync(user: User = Depends(student_only), db: Session = Depends(get_db)):
    """Pull busy times from the connected Google account's primary calendar."""
    if not user.google_refresh_token:
        raise HTTPException(400, "Connect your Google Calendar first.")
    if user.google_token_expiry is None or user.google_token_expiry < datetime.utcnow():
        try:
            access, expiry = google_cal.refresh_access_token(user.google_refresh_token)
        except Exception:
            raise HTTPException(502, "Google sign-in expired. Please connect Google Calendar again.")
        user.google_access_token, user.google_token_expiry = access, expiry
        db.commit()
    try:
        r0, r1, busy = google_cal.fetch_busy(user.google_access_token)
    except Exception:
        raise HTTPException(502, "Google Calendar didn't respond. Please try again.")
    rows = _store_calendar(db, user, r0, r1, [(s, e, "Google Calendar event") for s, e in busy], AvailabilitySource.google)
    return _import_result(db, user, len(busy), len(busy), rows, r0, r1)


@router.post("/google-sync", response_model=CalendarImportOut)
def google_sync(body: BusyBlocksIn, user: User = Depends(student_only), db: Session = Depends(get_db)):
    """Programmatic sync: accepts busy blocks directly (used by tests and
    the Postman collection)."""
    busy = [(b.start, b.end, "Busy") for b in body.busy]
    rows = _store_calendar(db, user, body.range_start, body.range_end, busy, AvailabilitySource.google)
    return _import_result(db, user, len(busy), len(busy), rows, body.range_start, body.range_end)

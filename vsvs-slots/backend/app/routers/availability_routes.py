import re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy.orm import Session

from ..auth import require_role
from ..database import get_db
from ..models import Availability, AvailabilitySource, BusyBlock, Role, User
from ..schemas import AvailabilityIn, AvailabilityOut, BusyBlocksIn
from ..services import google_cal

router = APIRouter(prefix="/availability", tags=["availability"])


@router.get("", response_model=list[AvailabilityOut])
def list_availability(
    user: User = Depends(require_role(Role.volunteer)), db: Session = Depends(get_db)
):
    return (
        db.query(Availability)
        .filter(Availability.volunteer_id == user.id)
        .order_by(Availability.start)
        .all()
    )


@router.post("", response_model=AvailabilityOut)
def add_availability(
    body: AvailabilityIn,
    user: User = Depends(require_role(Role.volunteer)),
    db: Session = Depends(get_db),
):
    if body.end <= body.start:
        raise HTTPException(422, "end must be after start")
    row = Availability(volunteer_id=user.id, start=body.start, end=body.end)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/{avail_id}", status_code=204)
def delete_availability(
    avail_id: int,
    user: User = Depends(require_role(Role.volunteer)),
    db: Session = Depends(get_db),
):
    row = db.get(Availability, avail_id)
    if not row or row.volunteer_id != user.id:
        raise HTTPException(404, "No such window")
    db.delete(row)
    db.commit()


def _store_free_windows(
    db: Session, user_id: int, range_start, range_end, busy: list[tuple]
):
    """Invert busy events into free windows and replace prior google rows.
    Busy blocks are also stored so slots can name concrete conflicts."""
    db.query(Availability).filter(
        Availability.volunteer_id == user_id,
        Availability.source == AvailabilitySource.google,
    ).delete()
    db.query(BusyBlock).filter(BusyBlock.volunteer_id == user_id).delete()
    for b_start, b_end in busy:
        db.add(BusyBlock(volunteer_id=user_id, start=b_start, end=b_end))
    cursor = range_start
    rows = 0
    for b_start, b_end in sorted(busy):
        if b_start > cursor:
            db.add(
                Availability(
                    volunteer_id=user_id,
                    start=cursor,
                    end=min(b_start, range_end),
                    source=AvailabilitySource.google,
                )
            )
            rows += 1
        cursor = max(cursor, b_end)
    if cursor < range_end:
        db.add(
            Availability(
                volunteer_id=user_id,
                start=cursor,
                end=range_end,
                source=AvailabilitySource.google,
            )
        )
        rows += 1
    db.commit()
    return rows


@router.post("/google-sync")
def google_sync(
    body: BusyBlocksIn,
    user: User = Depends(require_role(Role.volunteer)),
    db: Session = Depends(get_db),
):
    """Local stand-in for the Google Calendar free/busy API: accepts the
    busy blocks and stores the gaps as free windows. In the cloud version
    this payload comes from Google OAuth + the freeBusy endpoint."""
    rows = _store_free_windows(
        db,
        user.id,
        body.range_start,
        body.range_end,
        [(b.start, b.end) for b in body.busy],
    )
    return {"free_windows_created": rows}


@router.post("/google-live-sync")
def google_live_sync(
    user: User = Depends(require_role(Role.volunteer)),
    db: Session = Depends(get_db),
):
    """Pull real busy times from the connected Google account's primary
    calendar (freeBusy API), limited to the next GOOGLE_SYNC_DAYS days."""
    if not user.google_refresh_token:
        raise HTTPException(
            400, "No Google account connected — sign in with Google first."
        )
    if user.google_token_expiry is None or user.google_token_expiry < datetime.utcnow():
        try:
            access, expiry = google_cal.refresh_access_token(user.google_refresh_token)
        except Exception:
            raise HTTPException(
                502, "Google token refresh failed — try signing in with Google again."
            )
        user.google_access_token, user.google_token_expiry = access, expiry
        db.commit()
    try:
        range_start, range_end, busy = google_cal.fetch_busy(user.google_access_token)
    except Exception:
        raise HTTPException(502, "Google Calendar request failed — try again.")
    rows = _store_free_windows(db, user.id, range_start, range_end, busy)
    return {
        "synced_days": google_cal.SYNC_DAYS,
        "busy_blocks": len(busy),
        "free_windows_created": rows,
    }


ICS_DT = re.compile(r"^DT(START|END)(?:;[^:]*)?:(\d{8}T\d{6})", re.M)


@router.post("/ics-upload")
async def ics_upload(
    file: UploadFile,
    user: User = Depends(require_role(Role.volunteer)),
    db: Session = Depends(get_db),
):
    """Upload a .ics export of your calendar; events are treated as busy and
    the gaps within the covered range become free windows."""
    text = (await file.read()).decode(errors="ignore")
    events, current = [], {}
    for kind, stamp in ICS_DT.findall(text):
        current[kind] = datetime.strptime(stamp, "%Y%m%dT%H%M%S")
        if "START" in current and "END" in current:
            events.append((current.pop("START"), current.pop("END")))
    if not events:
        raise HTTPException(422, "No parseable events in file")
    range_start = min(e[0] for e in events).replace(hour=7, minute=0, second=0)
    range_end = max(e[1] for e in events).replace(hour=20, minute=0, second=0)
    rows = _store_free_windows(db, user.id, range_start, range_end, events)
    return {"events_parsed": len(events), "free_windows_created": rows}

from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import require_role
from ..database import get_db
from ..models import ClassSection, Role, Signup, SignupStatus, User
from ..schemas import StepsOut, StudentSummaryOut, UserOut
from ..services.views import count_available, section_out, student_context

router = APIRouter(prefix="/me", tags=["student"])


@router.get("/summary", response_model=StudentSummaryOut)
def summary(user: User = Depends(require_role(Role.student)), db: Session = Depends(get_db)):
    """Everything the student dashboard needs in one call: progress through
    the onboarding steps, calendar stats, and the student's schedule."""
    avail, busy = student_context(db, user)
    free_n, total = count_available(db, user, avail, busy)
    signups = db.query(Signup).filter(Signup.student_id == user.id).all()
    today = datetime.now().date()

    def views(status):
        secs = sorted(
            (su.section for su in signups if su.status == status),
            key=lambda s: (s.day, s.start_time),
        )
        return [section_out(s, user, avail, busy) for s in secs]

    assigned = views(SignupStatus.assigned)
    waitlisted = views(SignupStatus.waitlisted)
    steps = StepsOut(
        calendar=user.calendar_updated_at is not None,
        availability=user.availability_confirmed_at is not None,
        signup=len(signups) > 0,
        assignment=len(assigned) > 0,
    )
    if not steps.calendar:
        nxt = "calendar"
    elif not steps.availability:
        nxt = "availability"
    elif not steps.signup:
        nxt = "signup"
    elif not steps.assignment:
        nxt = "assignment"
    else:
        nxt = "done"
    return StudentSummaryOut(
        user=UserOut.model_validate(user),
        steps=steps,
        next_step=nxt,
        busy_count=len([b for b in busy if b.end.date() >= today]),
        available_opportunities=free_n,
        total_opportunities=total,
        assignments=assigned,
        waitlisted=waitlisted,
    )


class PreferencesIn(BaseModel):
    willing_to_be_team_leader: bool | None = None


@router.patch("/preferences", response_model=UserOut)
def preferences(body: PreferencesIn, user: User = Depends(require_role(Role.student)), db: Session = Depends(get_db)):
    if body.willing_to_be_team_leader is not None:
        user.willing_to_be_team_leader = body.willing_to_be_team_leader
    db.commit()
    db.refresh(user)
    return user

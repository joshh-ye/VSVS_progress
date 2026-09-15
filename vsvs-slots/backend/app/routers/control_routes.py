"""Control (admin) API. Everything here requires the control role and is the
only place student names + emails are listed together."""

import secrets

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import hash_password, require_role
from ..database import get_db
from ..models import ClassSection, Role, Signup, SignupStatus, TeacherAuthorization, User
from ..schemas import (
    ControlSummaryOut,
    ManualAssignIn,
    MatchingReport,
    PasscodeResetIn,
    PersonOut,
    SectionDetailOut,
    StudentRowOut,
    TeacherAuthIn,
    TeacherAuthOut,
    TeamLeaderIn,
)
from ..services.matching import run_matching
from ..services.views import section_detail_out

router = APIRouter(prefix="/control", tags=["control"], dependencies=[Depends(require_role(Role.control))])


@router.get("/summary", response_model=ControlSummaryOut)
def summary(db: Session = Depends(get_db)):
    students = db.query(User).filter(User.role == Role.student).all()
    sections = db.query(ClassSection).all()
    assigned_ids = {su.student_id for su in db.query(Signup).filter(Signup.status == SignupStatus.assigned)}
    waitlisted_ids = {su.student_id for su in db.query(Signup).filter(Signup.status == SignupStatus.waitlisted)}
    return ControlSummaryOut(
        students=len(students),
        sections=len(sections),
        assigned=len(assigned_ids),
        unassigned=len([s for s in students if s.id not in assigned_ids]),
        unfilled_positions=sum(s.open_spots for s in sections),
        waitlisted=len(waitlisted_ids - assigned_ids),
        sections_without_leader=sum(1 for s in sections if s.team_leader_id is None),
        teachers=db.query(User).filter(User.role == Role.teacher).count(),
        calendars_imported=sum(1 for s in students if s.calendar_updated_at is not None),
    )


@router.get("/sections", response_model=list[SectionDetailOut])
def sections(db: Session = Depends(get_db)):
    rows = db.query(ClassSection).order_by(ClassSection.day, ClassSection.school, ClassSection.start_time, ClassSection.name).all()
    return [section_detail_out(s) for s in rows]


@router.get("/students", response_model=list[StudentRowOut])
def students(db: Session = Depends(get_db)):
    rows = db.query(User).filter(User.role == Role.student).order_by(User.name).all()
    leads = {}
    for s in db.query(ClassSection).filter(ClassSection.team_leader_id.isnot(None)):
        leads.setdefault(s.team_leader_id, []).append(s.id)
    return [
        StudentRowOut(
            id=u.id,
            name=u.name,
            email=u.email,
            willing_to_be_team_leader=u.willing_to_be_team_leader,
            calendar_updated_at=u.calendar_updated_at,
            availability_confirmed_at=u.availability_confirmed_at,
            assigned_section_ids=[su.section_id for su in u.signups if su.status == SignupStatus.assigned],
            waitlisted_section_ids=[su.section_id for su in u.signups if su.status == SignupStatus.waitlisted],
            leads_section_ids=leads.get(u.id, []),
        )
        for u in rows
    ]


@router.post("/matching/run", response_model=MatchingReport)
def run(db: Session = Depends(get_db)):
    return run_matching(db)


# ------------------------------------------------------------ team leaders


@router.put("/sections/{section_id}/team-leader", response_model=SectionDetailOut)
def set_team_leader(section_id: int, body: TeamLeaderIn, db: Session = Depends(get_db)):
    section = db.get(ClassSection, section_id)
    if not section:
        raise HTTPException(404, "No such section")
    if body.student_id is None:
        section.team_leader_id = None
    else:
        if not any(su.student_id == body.student_id and su.status == SignupStatus.assigned for su in section.signups):
            raise HTTPException(422, "The team leader must be a student assigned to this section.")
        section.team_leader_id = body.student_id
    db.commit()
    db.refresh(section)
    return section_detail_out(section)


# ------------------------------------------------------- manual assignment


@router.post("/sections/{section_id}/assign", response_model=SectionDetailOut)
def manual_assign(
    section_id: int,
    body: ManualAssignIn,
    db: Session = Depends(get_db),
    control: User = Depends(require_role(Role.control)),
):
    """Place (or waitlist) a student in a section by hand. Assigned rows are
    locked so automatic matching never moves them."""
    section = db.get(ClassSection, section_id)
    student = db.get(User, body.student_id)
    if not section or not student or student.role != Role.student:
        raise HTTPException(404, "No such section or student")
    su = next((s for s in section.signups if s.student_id == student.id), None)
    if su is None:
        su = Signup(section_id=section.id, student_id=student.id, status=body.status)
        db.add(su)
    su.status = body.status
    su.locked = body.status == SignupStatus.assigned
    su.assigned_by = control.id
    if body.status == SignupStatus.assigned:
        # A student holds one seat: demote any other assignment.
        for other in student.signups:
            if other.section_id != section.id and other.status == SignupStatus.assigned:
                other.status = SignupStatus.waitlisted
                other.locked = False
                if other.section.team_leader_id == student.id:
                    other.section.team_leader_id = None
    elif section.team_leader_id == student.id:
        section.team_leader_id = None
    db.commit()
    db.refresh(section)
    return section_detail_out(section)


@router.delete("/sections/{section_id}/assign/{student_id}", response_model=SectionDetailOut)
def remove_from_section(section_id: int, student_id: int, db: Session = Depends(get_db)):
    section = db.get(ClassSection, section_id)
    if not section:
        raise HTTPException(404, "No such section")
    su = next((s for s in section.signups if s.student_id == student_id), None)
    if not su:
        raise HTTPException(404, "That student isn't in this section")
    freed = su.status == SignupStatus.assigned
    if section.team_leader_id == student_id:
        section.team_leader_id = None
    db.delete(su)
    db.commit()
    if freed:
        run_matching(db)
    db.expire_all()
    return section_detail_out(db.get(ClassSection, section_id))


# ------------------------------------------------------ teacher passcodes


def _auth_out(a: TeacherAuthorization, passcode: str | None = None) -> TeacherAuthOut:
    return TeacherAuthOut(
        id=a.id,
        name=a.name,
        email=a.email,
        school=a.school,
        active=a.active,
        created_at=a.created_at,
        activated=a.activated_user_id is not None,
        activated_user_id=a.activated_user_id,
        passcode=passcode,
    )


@router.get("/teachers", response_model=list[TeacherAuthOut])
def teachers(db: Session = Depends(get_db)):
    return [_auth_out(a) for a in db.query(TeacherAuthorization).order_by(TeacherAuthorization.name).all()]


@router.post("/teachers", response_model=TeacherAuthOut)
def create_teacher_auth(body: TeacherAuthIn, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.query(TeacherAuthorization).filter(TeacherAuthorization.email == email).first():
        raise HTTPException(409, "A passcode already exists for that email. Reset it instead.")
    passcode = body.passcode or secrets.token_hex(3).upper()
    a = TeacherAuthorization(name=body.name.strip(), email=email, school=body.school.strip(), passcode_hash=hash_password(passcode))
    db.add(a)
    db.commit()
    db.refresh(a)
    return _auth_out(a, passcode)


@router.post("/teachers/{auth_id}/reset", response_model=TeacherAuthOut)
def reset_passcode(auth_id: int, body: PasscodeResetIn | None = None, db: Session = Depends(get_db)):
    a = db.get(TeacherAuthorization, auth_id)
    if not a:
        raise HTTPException(404, "No such teacher")
    passcode = (body.passcode if body and body.passcode else None) or secrets.token_hex(3).upper()
    a.passcode_hash = hash_password(passcode)
    a.active = True
    db.commit()
    return _auth_out(a, passcode)


@router.post("/teachers/{auth_id}/toggle", response_model=TeacherAuthOut)
def toggle_teacher(auth_id: int, db: Session = Depends(get_db)):
    a = db.get(TeacherAuthorization, auth_id)
    if not a:
        raise HTTPException(404, "No such teacher")
    a.active = not a.active
    db.commit()
    return _auth_out(a)


@router.get("/leader-volunteers", response_model=list[PersonOut])
def leader_volunteers(db: Session = Depends(get_db)):
    """Students who said they're willing to be a team leader."""
    return db.query(User).filter(User.role == Role.student, User.willing_to_be_team_leader.is_(True)).order_by(User.name).all()

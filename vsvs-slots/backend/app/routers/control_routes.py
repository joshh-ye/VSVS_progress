"""Control (admin) API. Everything here requires the control role and is the
only place student names + emails are listed together."""

import secrets

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import hash_password, require_role
from ..config import FRONTEND_URL
from ..database import get_db
from ..models import ClassSection, Role, Signup, SignupStatus, TeacherAuthorization, User
from ..schemas import (
    CandidateGroupOut,
    ControlSummaryOut,
    ManualAssignIn,
    MatchingReport,
    PasscodeResetIn,
    PersonOut,
    SectionDetailOut,
    StudentRowOut,
    TeacherAuthIn,
    TeacherAuthOut,
    TeacherEmailIn,
    TeacherEmailResult,
    TeamLeaderIn,
)
from ..services import mailer
from ..services.candidates import resolve_candidate_group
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


@router.post("/teachers/email", response_model=list[TeacherEmailResult])
def email_teachers(body: TeacherEmailIn, db: Session = Depends(get_db)):
    """Emails each teacher authorization: an activated teacher gets a
    login link plus their upcoming class dates to double-check; a
    not-yet-activated one gets a freshly issued passcode plus the
    registration link. Issues a new passcode for every unactivated
    recipient (the old one isn't recoverable — it's stored hashed), so a
    re-send always hands out a code that still works."""
    q = db.query(TeacherAuthorization).filter(TeacherAuthorization.active.is_(True))
    if body.auth_ids is not None:
        q = q.filter(TeacherAuthorization.id.in_(body.auth_ids))
    results: list[TeacherEmailResult] = []
    for auth in q.order_by(TeacherAuthorization.name).all():
        try:
            if auth.activated_user_id:
                sections = (
                    db.query(ClassSection)
                    .filter(ClassSection.teacher_id == auth.activated_user_id, ClassSection.is_candidate.is_(False))
                    .order_by(ClassSection.day, ClassSection.start_time)
                    .all()
                )
                _send_confirm_dates_email(auth, sections)
                detail = f"Login link sent ({len(sections)} section(s) listed)."
            else:
                passcode = secrets.token_hex(3).upper()
                auth.passcode_hash = hash_password(passcode)
                db.commit()
                _send_passcode_email(auth, passcode)
                detail = "New passcode issued and emailed."
            results.append(TeacherEmailResult(id=auth.id, name=auth.name, email=auth.email, sent=True, detail=detail))
        except Exception as e:  # one bad address/SMTP hiccup shouldn't stop the batch
            results.append(TeacherEmailResult(id=auth.id, name=auth.name, email=auth.email, sent=False, detail=str(e)))
    return results


def _send_passcode_email(auth: TeacherAuthorization, passcode: str) -> None:
    register_url = f"{FRONTEND_URL}/teacher.html"
    text = (
        f"Hi {auth.name},\n\n"
        f"VSVS has a teacher account waiting for you at {auth.school or 'your school'}. "
        f"Use this passcode to activate it:\n\n"
        f"  Passcode: {passcode}\n\n"
        f"1. Go to {register_url}\n"
        f"2. Register with this email address ({auth.email}) and the passcode above\n"
        f"3. Set your own password, then add or confirm your class date(s) and times\n\n"
        f"Questions? Just reply to this email.\n\n"
        f"— VSVS"
    )
    html = (
        f"<p>Hi {auth.name},</p>"
        f"<p>VSVS has a teacher account waiting for you at {auth.school or 'your school'}. "
        f"Use this passcode to activate it:</p>"
        f"<p style='font-size:20px;letter-spacing:2px'><b>{passcode}</b></p>"
        f"<ol><li>Go to <a href='{register_url}'>{register_url}</a></li>"
        f"<li>Register with this email address (<b>{auth.email}</b>) and the passcode above</li>"
        f"<li>Set your own password, then add or confirm your class date(s) and times</li></ol>"
        f"<p>Questions? Just reply to this email.</p><p>— VSVS</p>"
    )
    mailer.send_email(auth.email, "VSVS: activate your teacher account", text, html)


def _send_confirm_dates_email(auth: TeacherAuthorization, sections: list[ClassSection]) -> None:
    login_url = f"{FRONTEND_URL}/teacher.html"
    if sections:
        lines = [f"  - {s.name}: {s.day.strftime('%A, %B %d')} {s.start_time.strftime('%-I:%M %p')}–{s.end_time.strftime('%-I:%M %p')}" for s in sections]
        list_text = "\n".join(lines)
        list_html = "".join(f"<li>{s.name}: {s.day.strftime('%A, %B %d')} {s.start_time.strftime('%-I:%M %p')}–{s.end_time.strftime('%-I:%M %p')}</li>" for s in sections)
    else:
        list_text = "  (no class dates on file yet)"
        list_html = "<li>(no class dates on file yet)</li>"
    text = (
        f"Hi {auth.name},\n\n"
        f"Please double-check the date(s) and time(s) on file for your VSVS class section(s):\n\n"
        f"{list_text}\n\n"
        f"Log in at {login_url} to confirm or correct these before volunteers sign up.\n\n"
        f"— VSVS"
    )
    html = (
        f"<p>Hi {auth.name},</p>"
        f"<p>Please double-check the date(s) and time(s) on file for your VSVS class section(s):</p>"
        f"<ul>{list_html}</ul>"
        f"<p>Log in at <a href='{login_url}'>{login_url}</a> to confirm or correct these before volunteers sign up.</p>"
        f"<p>— VSVS</p>"
    )
    mailer.send_email(auth.email, "VSVS: please confirm your class date(s)", text, html)


@router.get("/candidates", response_model=list[CandidateGroupOut])
def candidate_groups(db: Session = Depends(get_db)):
    """Classrooms still waiting on real sign-up demand to pick their day."""
    rows = db.query(ClassSection).filter(ClassSection.is_candidate.is_(True)).order_by(ClassSection.candidate_group, ClassSection.candidate_rank).all()
    groups: dict[str, list[ClassSection]] = {}
    for s in rows:
        groups.setdefault(s.candidate_group, []).append(s)
    return [CandidateGroupOut(candidate_group=g, candidates=[section_detail_out(s) for s in secs]) for g, secs in groups.items()]


@router.post("/candidates/{group}/resolve", response_model=SectionDetailOut)
def resolve_candidates(group: str, db: Session = Depends(get_db)):
    winner = resolve_candidate_group(db, group)
    if not winner:
        raise HTTPException(404, "No such candidate group")
    return section_detail_out(winner)


@router.get("/leader-volunteers", response_model=list[PersonOut])
def leader_volunteers(db: Session = Depends(get_db)):
    """Students who said they're willing to be a team leader."""
    return db.query(User).filter(User.role == Role.student, User.willing_to_be_team_leader.is_(True)).order_by(User.name).all()

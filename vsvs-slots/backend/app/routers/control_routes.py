"""Control (admin) API. Everything here requires the control role and is the
only place student names + emails are listed together."""

import csv
import io
import random
import secrets
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import hash_password, require_role
from ..database import get_db
from ..models import ClassSection, EmailTemplate, Role, Signup, SignupStatus, TeacherAuthorization, User
from ..schemas import (
    AutoTeamLeaderResult,
    AutoTeamLeadersIn,
    CampaignDraftIn,
    CampaignPreviewOut,
    CampaignRecipientOut,
    CampaignSendIn,
    ExcludeClassIn,
    ExcludeResult,
    EmailTemplateIn,
    EmailTemplateOut,
    CandidateGroupOut,
    ControlSummaryOut,
    ManualAssignIn,
    MatchingReport,
    PasscodeResetIn,
    PersonOut,
    SectionDetailOut,
    StudentEditIn,
    StudentRowOut,
    TeacherAuthIn,
    TeacherAuthOut,
    TeacherEmailResult,
    TeamLeaderIn,
)
from ..services import campaigns, mailer
from ..services.candidates import resolve_candidate_group
from ..services.matching import run_matching, series_key
from ..services.views import section_detail_out
from ..validation import allowed_domains_text, is_allowed_student_email

router = APIRouter(prefix="/control", tags=["control"], dependencies=[Depends(require_role(Role.control))])


def _series_reps(db: Session) -> list[ClassSection]:
    """One ClassSection per recurring weekly class (same teacher + name) —
    the earliest instance stands in for the whole series. Sections repeat
    identically every week, so counting every week's row separately would
    inflate section/position counts by the number of weeks in the program."""
    reps: dict[tuple[int, str], ClassSection] = {}
    for s in db.query(ClassSection).order_by(ClassSection.day).all():
        reps.setdefault((s.teacher_id, s.name), s)
    return list(reps.values())


@router.get("/summary", response_model=ControlSummaryOut)
def summary(db: Session = Depends(get_db)):
    students = db.query(User).filter(User.role == Role.student).all()
    reps = _series_reps(db)
    assigned_ids = {su.student_id for su in db.query(Signup).filter(Signup.status == SignupStatus.assigned)}
    waitlisted_ids = {su.student_id for su in db.query(Signup).filter(Signup.status == SignupStatus.waitlisted)}
    return ControlSummaryOut(
        students=len(students),
        sections=len(reps),
        assigned=len(assigned_ids),
        unassigned=len([s for s in students if s.id not in assigned_ids]),
        unfilled_positions=sum(s.open_spots for s in reps),
        waitlisted=len(waitlisted_ids - assigned_ids),
        sections_without_leader=sum(1 for s in reps if s.team_leader_id is None),
        teachers=db.query(User).filter(User.role == Role.teacher).count(),
        calendars_imported=sum(1 for s in students if s.calendar_updated_at is not None),
    )


@router.get("/sections", response_model=list[SectionDetailOut])
def sections(db: Session = Depends(get_db)):
    rows = db.query(ClassSection).order_by(ClassSection.day, ClassSection.school, ClassSection.start_time, ClassSection.name).all()
    return [section_detail_out(s) for s in rows]


def _leads_map(db: Session) -> dict[int, list[int]]:
    leads: dict[int, list[int]] = {}
    for s in db.query(ClassSection).filter(ClassSection.team_leader_id.isnot(None)):
        leads.setdefault(s.team_leader_id, []).append(s.id)
    return leads


def _student_row(u: User, leads: dict[int, list[int]]) -> StudentRowOut:
    return StudentRowOut(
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


@router.get("/students", response_model=list[StudentRowOut])
def students(db: Session = Depends(get_db)):
    rows = db.query(User).filter(User.role == Role.student).order_by(User.name).all()
    leads = _leads_map(db)
    return [_student_row(u, leads) for u in rows]


@router.put("/students/{student_id}", response_model=StudentRowOut)
def edit_student(student_id: int, body: StudentEditIn, db: Session = Depends(get_db)):
    """Fix a student's name or email (typos at registration, name changes,
    etc). Doesn't touch their sign-ups, availability, or password."""
    student = db.get(User, student_id)
    if not student or student.role != Role.student:
        raise HTTPException(404, "No such student")
    email = body.email.lower()
    if not is_allowed_student_email(email):
        raise HTTPException(422, f"Email must be {allowed_domains_text()}")
    student.name = body.name.strip()
    student.email = email
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Another account already uses that email.")
    db.refresh(student)
    return _student_row(student, _leads_map(db))


# ------------------------------------------------------------ mass emails


def _campaign_key(key: str) -> str:
    if key not in campaigns.DEFAULT_TEMPLATES:
        raise HTTPException(404, "No such email")
    return key


@router.get("/templates/{key}", response_model=EmailTemplateOut)
def get_template(key: str, db: Session = Depends(get_db)):
    subject, body, is_default = campaigns.template(db, _campaign_key(key))
    return EmailTemplateOut(key=key, subject=subject, body=body, is_default=is_default)


@router.put("/templates/{key}", response_model=EmailTemplateOut)
def save_template(key: str, body: EmailTemplateIn, db: Session = Depends(get_db)):
    row = db.get(EmailTemplate, _campaign_key(key)) or EmailTemplate(key=key)
    row.subject, row.body, row.updated_at = body.subject.strip(), body.body, datetime.utcnow()
    db.add(row)
    db.commit()
    return EmailTemplateOut(key=key, subject=row.subject, body=row.body, is_default=False)


@router.delete("/templates/{key}", response_model=EmailTemplateOut)
def reset_template(key: str, db: Session = Depends(get_db)):
    """Drop the saved version and go back to the built-in default."""
    row = db.get(EmailTemplate, _campaign_key(key))
    if row:
        db.delete(row)
        db.commit()
    subject, body, _ = campaigns.template(db, key)
    return EmailTemplateOut(key=key, subject=subject, body=body, is_default=True)


@router.post("/campaigns/{key}/preview", response_model=CampaignPreviewOut)
def preview_campaign(key: str, draft: CampaignDraftIn | None = None, db: Session = Depends(get_db)):
    """Exactly what each recipient would get, using the saved template or
    an unsaved draft of it. Sends nothing."""
    title, _, _, placeholders = campaigns.DEFAULT_TEMPLATES[_campaign_key(key)]
    subject, body, is_default = campaigns.template(db, key)
    if draft and draft.subject is not None:
        subject = draft.subject
    if draft and draft.body is not None:
        body = draft.body
    out = []
    for r in campaigns.recipients(db, key):
        text, _ = campaigns.render(body, r.values)
        out.append(CampaignRecipientOut(id=r.id, name=r.name, email=r.email, note=r.note,
                                        subject=subject.replace("{name}", r.name), text=text))
    return CampaignPreviewOut(key=key, title=title, subject=subject, body=body, is_default=is_default,
                              placeholders=placeholders, recipients=out)


@router.post("/campaigns/{key}/send", response_model=list[TeacherEmailResult])
def send_campaign(key: str, body: CampaignSendIn, db: Session = Depends(get_db)):
    """Send the (possibly edited) email to the chosen recipients only."""
    _campaign_key(key)
    chosen = set(body.ids)
    results: list[TeacherEmailResult] = []
    for r in campaigns.recipients(db, key):
        if r.id not in chosen:
            continue
        try:
            values = dict(r.values)
            if r.prepare:
                values.update(r.prepare())
            text, html = campaigns.render(body.body, values)
            mailer.send_email(r.email, body.subject.replace("{name}", r.name), text, html)
            results.append(TeacherEmailResult(id=r.id, name=r.name, email=r.email, sent=True, detail="Sent."))
        except Exception as e:  # one bad address/SMTP hiccup shouldn't stop the batch
            results.append(TeacherEmailResult(id=r.id, name=r.name, email=r.email, sent=False, detail=str(e)))
    return results


@router.post("/matching/run", response_model=MatchingReport)
def run(rebalance: bool = False, dry_run: bool = False, db: Session = Depends(get_db)):
    return run_matching(db, rebalance=rebalance, dry_run=dry_run)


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


@router.post("/team-leaders/auto", response_model=list[AutoTeamLeaderResult])
def auto_team_leaders(body: AutoTeamLeadersIn, db: Session = Depends(get_db)):
    """Pick one team leader per weekly class, at random from the students
    assigned to it: first among `priority_emails`, then among students
    willing to lead, then anyone assigned. The leader is set on every
    upcoming visit of the class."""
    priority = {e.strip().lower() for e in body.priority_emails if e.strip()}
    today = datetime.now().date()
    classes: dict[tuple, list[ClassSection]] = {}
    for s in db.query(ClassSection).filter(ClassSection.day >= today, ClassSection.excluded.is_(False)).all():
        classes.setdefault(series_key(s), []).append(s)
    results: list[AutoTeamLeaderResult] = []
    for visits in sorted(classes.values(), key=lambda v: (v[0].school, v[0].name)):
        first = visits[0]
        current = {s.team_leader_id for s in visits}
        # Assigned on every visit (matching places whole classes).
        roster = None
        for s in visits:
            ids = {su.student_id: su.student for su in s.signups if su.status == SignupStatus.assigned}
            roster = ids if roster is None else {k: v for k, v in roster.items() if k in ids}
        roster = roster or {}
        if not body.replace_existing and len(current) == 1 and None not in current and next(iter(current)) in roster:
            results.append(AutoTeamLeaderResult(section_name=first.name, school=first.school,
                                                 leader=roster[next(iter(current))].name, reason="kept existing"))
            continue
        if not roster:
            for s in visits:
                s.team_leader_id = None
            results.append(AutoTeamLeaderResult(section_name=first.name, school=first.school, leader=None,
                                                reason="nobody assigned"))
            continue
        students_ = list(roster.values())
        for reason, pool in (
            ("priority list", [u for u in students_ if u.email.lower() in priority]),
            ("willing to lead", [u for u in students_ if u.willing_to_be_team_leader]),
            ("random", students_),
        ):
            if pool:
                pick = random.choice(pool)
                break
        for s in visits:
            s.team_leader_id = pick.id
        results.append(AutoTeamLeaderResult(section_name=first.name, school=first.school, leader=pick.name,
                                            reason=reason))
    db.commit()
    return results


# ---------------------------------------------------- excluded classes


def _class_visits(db: Session, section: ClassSection) -> list[ClassSection]:
    """Every upcoming visit of the weekly class `section` belongs to."""
    key = series_key(section)
    today = datetime.now().date()
    visits = [s for s in db.query(ClassSection).filter(ClassSection.day >= today).all() if series_key(s) == key]
    return visits if section in visits else visits + [section]


@router.post("/sections/{section_id}/exclude", response_model=list[SectionDetailOut])
def exclude_class(section_id: int, body: ExcludeClassIn, db: Session = Depends(get_db)):
    """Exclude (or restore) a whole weekly class. Nothing is reassigned
    until control runs matching."""
    section = db.get(ClassSection, section_id)
    if not section:
        raise HTTPException(404, "No such section")
    visits = _class_visits(db, section)
    for s in visits:
        s.excluded = body.excluded
        s.excluded_reason = body.reason if body.excluded else None
    db.commit()
    return [section_detail_out(s) for s in visits]


@router.post("/sections/exclude-empty", response_model=list[ExcludeResult])
def exclude_empty_classes(dry_run: bool = False, db: Session = Depends(get_db)):
    """Exclude, as closed for low volume, every weekly class with nobody
    assigned on any upcoming visit — except that a teacher always keeps at
    least one active class: if all of theirs are empty, the one with the
    most sign-up requests stays open (reported with kept=True). dry_run
    returns the plan without changing anything."""
    today = datetime.now().date()
    classes: dict[tuple, list[ClassSection]] = {}
    for s in db.query(ClassSection).filter(ClassSection.day >= today, ClassSection.excluded.is_(False)).all():
        classes.setdefault(series_key(s), []).append(s)
    by_teacher: dict[int, list[list[ClassSection]]] = {}
    for visits in classes.values():
        by_teacher.setdefault(visits[0].teacher_id, []).append(visits)
    keep: set[int] = set()
    for teacher_classes in by_teacher.values():
        empty = [v for v in teacher_classes if not any(s.assigned_count for s in v)]
        if len(empty) == len(teacher_classes):
            best = max(empty, key=lambda v: (max(s.waitlist_count for s in v), -v[0].id))
            keep.add(best[0].id)
    out: list[ExcludeResult] = []
    for visits in sorted(classes.values(), key=lambda v: (v[0].school, v[0].name)):
        if any(s.assigned_count for s in visits):
            continue
        kept = visits[0].id in keep
        if not kept and not dry_run:
            for s in visits:
                s.excluded, s.excluded_reason = True, "low_volume"
        out.append(ExcludeResult(school=visits[0].school, section_name=visits[0].name,
                                 teacher=visits[0].teacher.name, kept=kept))
    if not dry_run:
        db.commit()
    return out


# ------------------------------------------------------- manual assignment


@router.post("/sections/{section_id}/assign", response_model=SectionDetailOut)
def manual_assign(
    section_id: int,
    body: ManualAssignIn,
    db: Session = Depends(get_db),
    control: User = Depends(require_role(Role.control)),
):
    """Place (or waitlist) a student in a section's weekly class by hand —
    every upcoming visit of it, like matching does. Assigned rows are
    locked so automatic matching never moves them."""
    section = db.get(ClassSection, section_id)
    student = db.get(User, body.student_id)
    if not section or not student or student.role != Role.student:
        raise HTTPException(404, "No such section or student")
    key = series_key(section)
    today = datetime.now().date()
    visits = [
        s for s in db.query(ClassSection).filter(ClassSection.day >= today).all()
        if series_key(s) == key and s.id != section.id
    ] + [section]
    visit_ids = {s.id for s in visits}
    for s in visits:
        su = next((x for x in s.signups if x.student_id == student.id), None)
        if su is None:
            su = Signup(section_id=s.id, student_id=student.id, status=body.status)
            db.add(su)
        su.status = body.status
        su.locked = body.status == SignupStatus.assigned
        su.assigned_by = control.id
        if body.status != SignupStatus.assigned and s.team_leader_id == student.id:
            s.team_leader_id = None
    if body.status == SignupStatus.assigned:
        # A student holds one class: demote any other assignment.
        for other in student.signups:
            if other.section_id not in visit_ids and other.status == SignupStatus.assigned:
                other.status = SignupStatus.waitlisted
                other.locked = False
                if other.section.team_leader_id == student.id:
                    other.section.team_leader_id = None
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
    if section.team_leader_id == student_id:
        section.team_leader_id = None
    db.delete(su)
    db.commit()
    db.expire_all()
    return section_detail_out(db.get(ClassSection, section_id))


# ------------------------------------------------------------------ export


def _cell(v) -> str:
    """Neutralise spreadsheet formulas in user-supplied text."""
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


@router.get("/export/students.csv")
def export_students_csv(db: Session = Depends(get_db)):
    """Every student and every sign-up: one row per (student, requested
    section), plus one row for students with no sign-up at all."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["name", "email", "registered", "willing_to_lead", "calendar_imported", "availability_confirmed",
                "signup_status", "school", "section", "date", "start", "end", "team_leader", "manual_assignment"])
    yn = lambda b: "yes" if b else "no"
    for u in db.query(User).filter(User.role == Role.student).order_by(User.name).all():
        base = [_cell(u.name), _cell(u.email), f"{u.created_at:%Y-%m-%d}", yn(u.willing_to_be_team_leader),
                yn(u.calendar_updated_at), yn(u.availability_confirmed_at)]
        signups = sorted(u.signups, key=lambda su: (su.status != SignupStatus.assigned, su.section.day))
        if not signups:
            w.writerow(base + ["no sign-up"] + [""] * 7)
        for su in signups:
            sec = su.section
            w.writerow(base + [su.status.value, _cell(sec.school), _cell(sec.name), sec.day.isoformat(),
                               f"{sec.start_time:%H:%M}", f"{sec.end_time:%H:%M}",
                               yn(sec.team_leader_id == u.id), yn(su.locked)])
    return Response(
        "\ufeff" + out.getvalue(),  # BOM so Excel reads UTF-8 names correctly
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="vsvs-students-{date.today().isoformat()}.csv"'},
    )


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
        low_priority=bool(a.activated_user and a.activated_user.low_priority),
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


@router.post("/teachers/{auth_id}/low-priority", response_model=TeacherAuthOut)
def toggle_low_priority(auth_id: int, db: Session = Depends(get_db)):
    """Flip whether rebalancing fills this teacher's classes last."""
    a = db.get(TeacherAuthorization, auth_id)
    if not a or not a.activated_user:
        raise HTTPException(404, "No activated teacher account for that authorization")
    a.activated_user.low_priority = not a.activated_user.low_priority
    db.commit()
    return _auth_out(a)


@router.post("/teachers/{auth_id}/toggle", response_model=TeacherAuthOut)
def toggle_teacher(auth_id: int, db: Session = Depends(get_db)):
    a = db.get(TeacherAuthorization, auth_id)
    if not a:
        raise HTTPException(404, "No such teacher")
    a.active = not a.active
    db.commit()
    return _auth_out(a)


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

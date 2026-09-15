"""Demo data so the whole workflow can be shown right after
`docker compose up --build`.

Runs once, when the database has no users. Creates:
  * the control account (always, even when demo seeding is off)
  * two activated teachers + one not-yet-activated teacher passcode
  * class sections at two schools over the next six weeks
  * students with imported calendars, sign-ups, matching results and
    team leaders — plus one brand-new student with nothing done yet so the
    onboarding flow can be demonstrated from the start.

All accounts are listed in the README.
"""

import random
from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session

from .auth import hash_password
from .config import CONTROL_EMAIL, CONTROL_NAME, CONTROL_PASSWORD, SEED_DEMO
from .models import AvailabilitySource, ClassSection, Role, Signup, SignupStatus, TeacherAuthorization, User
from .routers.availability_routes import _store_calendar, program_range
from .services.matching import run_matching

DEMO_PASSWORD = "vsvs1234"
TEACHER_PASSCODE = "TEACH-2026"


def ensure_control(db: Session) -> User:
    user = db.query(User).filter(User.email == CONTROL_EMAIL).first()
    if not user:
        user = User(name=CONTROL_NAME, email=CONTROL_EMAIL, password_hash=hash_password(CONTROL_PASSWORD), role=Role.control)
        db.add(user)
        db.commit()
    elif user.role != Role.control:
        user.role = Role.control
        db.commit()
    return user


def _next_weekday(start: date, weekday: int) -> date:
    d = start
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d


def seed_demo(db: Session) -> bool:
    if db.query(User).filter(User.role != Role.control).count() > 0:
        return False
    if not SEED_DEMO:
        return False
    rng = random.Random(2026)
    today = date.today()

    # ---- teachers (passcodes issued by control, two already activated)
    teachers_spec = [
        ("Dr. Alicia Smith", "asmith@jeffersonms.org", "Jefferson Middle School", True),
        ("Mr. Daniel Garcia", "dgarcia@lincolnes.org", "Lincoln Elementary", True),
        ("Ms. Priya Patel", "ppatel@hillsboro.org", "Hillsboro High School", False),
    ]
    teachers: dict[str, User] = {}
    for name, email, school, activated in teachers_spec:
        auth = TeacherAuthorization(name=name, email=email, school=school, passcode_hash=hash_password(TEACHER_PASSCODE))
        db.add(auth)
        if activated:
            u = User(name=name, email=email, password_hash=hash_password(DEMO_PASSWORD), role=Role.teacher)
            db.add(u)
            db.flush()
            auth.activated_user_id = u.id
            teachers[school] = u
    db.flush()

    # ---- sections: next six weeks, weekdays
    sections: list[ClassSection] = []
    monday = _next_weekday(today + timedelta(days=3), 0)
    for week in range(6):
        wk = monday + timedelta(weeks=week)
        # Jefferson: Tue + Thu, three sections each, 10–11 and 11–12
        for dow, secs in ((1, ("Section 1", "Section 2", "Section 3")), (3, ("Section 4", "Section 5"))):
            d = wk + timedelta(days=dow)
            for i, sec in enumerate(secs):
                start_h = 10 if i < 2 else 11
                sections.append(
                    ClassSection(
                        teacher_id=teachers["Jefferson Middle School"].id,
                        school="Jefferson Middle School",
                        name=f"7th Grade Science — {sec}",
                        location=f"Room {201 + i}",
                        day=d,
                        start_time=time(start_h, 0),
                        end_time=time(start_h + 1, 0),
                        capacity=4,
                        min_size=2,
                    )
                )
        # Lincoln: Wed, two sections 1–2 pm; Fri one section 9–10
        d = wk + timedelta(days=2)
        for i, sec in enumerate(("Section A", "Section B")):
            sections.append(
                ClassSection(
                    teacher_id=teachers["Lincoln Elementary"].id,
                    school="Lincoln Elementary",
                    name=f"4th Grade STEM — {sec}",
                    location="Science Lab" if i == 0 else "Room 12",
                    day=d,
                    start_time=time(13, 0),
                    end_time=time(14, 0),
                    capacity=3,
                    min_size=2,
                )
            )
        sections.append(
            ClassSection(
                teacher_id=teachers["Lincoln Elementary"].id,
                school="Lincoln Elementary",
                name="5th Grade Chemistry — Section C",
                location="Room 8",
                day=wk + timedelta(days=4),
                start_time=time(9, 0),
                end_time=time(10, 0),
                capacity=3,
                min_size=2,
            )
        )
    db.add_all(sections)
    db.flush()

    # ---- students
    first = ["Joshua", "Jane", "Alex", "Maya", "Ethan", "Sofia", "Liam", "Ava", "Noah", "Emma", "Lucas", "Mia", "Owen", "Zoe"]
    last = ["Ye", "Doe", "Smith", "Chen", "Patel", "Nguyen", "Brown", "Kim", "Lopez", "Wilson", "Park", "Davis", "Reed", "Khan"]
    students: list[User] = []
    for i in range(14):
        u = User(
            name=f"{first[i]} {last[i]}",
            email=f"{first[i].lower()}.{last[i].lower()}@vanderbilt.edu",
            password_hash=hash_password(DEMO_PASSWORD),
            role=Role.student,
            willing_to_be_team_leader=(i % 3 == 0),
        )
        db.add(u)
        students.append(u)
    # A brand-new student for the onboarding demo: nothing imported yet.
    fresh = User(name="Demo Student", email="demo.student@vanderbilt.edu", password_hash=hash_password(DEMO_PASSWORD), role=Role.student, willing_to_be_team_leader=True)
    db.add(fresh)
    db.flush()

    # ---- calendars: a synthetic weekly class schedule per student
    r0, r1 = program_range(db)
    for u in students:
        busy = []
        # 3–4 recurring classes at fixed weekday/hour combos
        combos = rng.sample([(0, 9), (0, 13), (1, 10), (1, 14), (2, 9), (2, 13), (3, 11), (3, 15), (4, 9), (4, 10)], k=rng.randint(3, 5))
        d = r0.date()
        while d < r1.date():
            for dow, hour in combos:
                if d.weekday() == dow:
                    busy.append((datetime.combine(d, time(hour, 0)), datetime.combine(d, time(hour + 1, 15)), "Class"))
            d += timedelta(days=1)
        _store_calendar(db, u, r0, r1, busy, AvailabilitySource.ics)
        u.availability_confirmed_at = datetime.utcnow()
    db.commit()

    # ---- sign-ups: each student requests 1–2 sections they're free for,
    # skewed toward the first weeks so some sections overflow → waitlists.
    from .services.matching import student_free_for
    from .models import Availability

    # Only the first week's sections, so demand exceeds seats in a few of
    # them and the control dashboard shows waitlists and shortages.
    early = [s for s in sections if s.day < monday + timedelta(weeks=1)]
    popular = early[:3]  # everyone loves the first Tuesday
    for u in students:
        avail = db.query(Availability).filter(Availability.volunteer_id == u.id).all()
        options = [s for s in early if student_free_for(avail, s)]
        rng.shuffle(options)
        options.sort(key=lambda s: s not in popular)
        for s in options[: rng.randint(1, 2)]:
            status = SignupStatus.assigned if s.open_spots > 0 else SignupStatus.waitlisted
            db.add(Signup(section_id=s.id, student_id=u.id, status=status))
            db.flush()
    db.commit()
    run_matching(db)

    # ---- team leaders: pick a willing assigned student for most sections
    db.expire_all()
    for s in db.query(ClassSection).all():
        cands = [su.student for su in s.assigned_signups if su.student.willing_to_be_team_leader]
        if cands and rng.random() < 0.8:
            s.team_leader_id = cands[0].id
    db.commit()
    return True

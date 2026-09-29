import enum
from datetime import date, datetime, time

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class Role(str, enum.Enum):
    student = "student"  # Vanderbilt volunteer
    teacher = "teacher"  # partner-school teacher, activated with a passcode
    control = "control"  # VSVS program admin


class SignupStatus(str, enum.Enum):
    assigned = "assigned"
    waitlisted = "waitlisted"


class AvailabilitySource(str, enum.Enum):
    manual = "manual"
    google = "google"
    ics = "ics"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(Enum(Role))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Students only ------------------------------------------------------
    # "I am willing to be a team leader" from registration. This is NOT the
    # same as being a team leader: control assigns exactly one leader per
    # section (ClassSection.team_leader_id).
    willing_to_be_team_leader: Mapped[bool] = mapped_column(Boolean, default=False)
    # When the student last imported/synced/edited their calendar, and how.
    calendar_updated_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    calendar_source: Mapped[AvailabilitySource | None] = mapped_column(
        Enum(AvailabilitySource), default=None
    )
    # Students must explicitly confirm the availability the site derived
    # before it is used for matching. Cleared whenever the calendar changes.
    availability_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)

    # Teachers only ------------------------------------------------------
    # Rebalancing matching fills this teacher's classes last (e.g. they
    # never confirmed their schedule). Set by control.
    low_priority: Mapped[bool] = mapped_column(Boolean, default=False)

    # Google Calendar connection (optional, read-only free/busy) -----------
    google_refresh_token: Mapped[str | None] = mapped_column(String(512), default=None)
    google_access_token: Mapped[str | None] = mapped_column(String(2048), default=None)
    google_token_expiry: Mapped[datetime | None] = mapped_column(DateTime, default=None)

    @property
    def google_connected(self) -> bool:
        return self.google_refresh_token is not None

    sections: Mapped[list["ClassSection"]] = relationship(
        back_populates="teacher", foreign_keys="ClassSection.teacher_id"
    )
    signups: Mapped[list["Signup"]] = relationship(
        back_populates="student", foreign_keys="Signup.student_id"
    )
    availabilities: Mapped[list["Availability"]] = relationship(
        back_populates="student", cascade="all, delete-orphan"
    )


class TeacherAuthorization(Base):
    """Control-issued passcode that lets a teacher activate an account.

    Only teachers who register with a matching (email, passcode) pair get the
    teacher role; the backend enforces this in /auth/teacher/register.
    """

    __tablename__ = "teacher_authorizations"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    school: Mapped[str] = mapped_column(String(200), default="")
    passcode_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    # Set once a teacher account has been activated with this passcode.
    activated_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )

    activated_user: Mapped[User | None] = relationship(foreign_keys=[activated_user_id])


class ClassSection(Base):
    """One class section a teacher needs volunteers for: a specific
    date/time, a capacity, the assigned volunteers, and one team leader.

    Teacher ── ClassSection ── {signups (assigned / waitlisted), team leader}
    """

    __tablename__ = "class_sections"

    id: Mapped[int] = mapped_column(primary_key=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    school: Mapped[str] = mapped_column(String(200), default="")
    name: Mapped[str] = mapped_column(String(200))  # e.g. "CHEM 102 — Section 4"
    location: Mapped[str] = mapped_column(String(200), default="")
    notes: Mapped[str] = mapped_column(String(500), default="")
    day: Mapped[date] = mapped_column(Date)
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)
    capacity: Mapped[int] = mapped_column(Integer, default=6)
    min_size: Mapped[int] = mapped_column(Integer, default=3)
    # Exactly one designated leader per section, chosen by control from the
    # assigned volunteers (ideally those willing_to_be_team_leader).
    team_leader_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )

    # A classroom whose teacher listed multiple preferred days starts as
    # several candidate rows (same candidate_group, one per preferred day).
    # Real student sign-up demand decides the winner; see services/candidates.py.
    is_candidate: Mapped[bool] = mapped_column(Boolean, default=False)
    candidate_group: Mapped[str | None] = mapped_column(String(64), default=None, index=True)
    candidate_rank: Mapped[int | None] = mapped_column(Integer, default=None)

    # Excluded by control: the section (and its sign-ups) stays visible, but
    # matching ignores it and places its students elsewhere. Set per weekly
    # class. excluded_reason is "low_volume" (closed for too few sign-ups;
    # the teacher can be emailed) or "manual".
    excluded: Mapped[bool] = mapped_column(Boolean, default=False)
    excluded_reason: Mapped[str | None] = mapped_column(String(40), default=None)

    teacher: Mapped[User] = relationship(back_populates="sections", foreign_keys=[teacher_id])
    team_leader: Mapped[User | None] = relationship(foreign_keys=[team_leader_id])
    signups: Mapped[list["Signup"]] = relationship(
        back_populates="section", cascade="all, delete-orphan"
    )

    @property
    def start_dt(self) -> datetime:
        return datetime.combine(self.day, self.start_time)

    @property
    def end_dt(self) -> datetime:
        return datetime.combine(self.day, self.end_time)

    @property
    def assigned_signups(self) -> list["Signup"]:
        return [s for s in self.signups if s.status == SignupStatus.assigned]

    @property
    def waitlisted_signups(self) -> list["Signup"]:
        return [s for s in self.signups if s.status == SignupStatus.waitlisted]

    @property
    def assigned_count(self) -> int:
        return len(self.assigned_signups)

    @property
    def waitlist_count(self) -> int:
        return len(self.waitlisted_signups)

    @property
    def open_spots(self) -> int:
        return max(0, self.capacity - self.assigned_count)


class Signup(Base):
    """A student's request for a section, and the matching result.

    status = assigned  → the student has a seat in this section
    status = waitlisted → requested but no seat (yet)

    `locked` marks a manual assignment made by control: the matching engine
    treats it as fixed and will never move that student. `assigned_by` records
    who placed them. This is what lets manual reassignment be added cleanly.
    """

    __tablename__ = "section_signups"
    __table_args__ = (UniqueConstraint("section_id", "student_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    section_id: Mapped[int] = mapped_column(ForeignKey("class_sections.id", ondelete="CASCADE"))
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[SignupStatus] = mapped_column(Enum(SignupStatus, name="signup_state"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    assigned_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )

    section: Mapped[ClassSection] = relationship(back_populates="signups")
    student: Mapped[User] = relationship(back_populates="signups", foreign_keys=[student_id])


class ScheduleSkip(Base):
    """One class's use of its single "skip this week" action — recorded so
    it can be undone once, and so a class can't use the shared makeup week
    twice. `snapshot` maps ClassSection id (as a string, JSON keys are
    always strings) to that section's day (ISO date) before the skip."""

    __tablename__ = "schedule_skips"

    id: Mapped[int] = mapped_column(primary_key=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class EmailTemplate(Base):
    """A control-editable email. `body` is plain text with {name} and
    {link} placeholders; blank lines separate paragraphs in the HTML part."""

    __tablename__ = "email_templates"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(String(5000))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class BusyBlock(Base):
    """A window when a student is BUSY, from a calendar import. Used to
    draw the weekly preview and to name concrete conflicts on sections."""

    __tablename__ = "busy_blocks"

    id: Mapped[int] = mapped_column(primary_key=True)
    volunteer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    start: Mapped[datetime] = mapped_column(DateTime)
    end: Mapped[datetime] = mapped_column(DateTime)
    title: Mapped[str] = mapped_column(String(200), default="")


class Availability(Base):
    """A window when a student is FREE. Calendar imports store the inverse
    of busy events as free windows within the imported range; manual edits
    are stored with source=manual."""

    __tablename__ = "availabilities"

    id: Mapped[int] = mapped_column(primary_key=True)
    volunteer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    start: Mapped[datetime] = mapped_column(DateTime)
    end: Mapped[datetime] = mapped_column(DateTime)
    source: Mapped[AvailabilitySource] = mapped_column(
        Enum(AvailabilitySource), default=AvailabilitySource.manual
    )

    student: Mapped[User] = relationship(back_populates="availabilities")

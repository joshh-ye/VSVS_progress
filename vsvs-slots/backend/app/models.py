import enum
from datetime import datetime, date, time

from sqlalchemy import (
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
    teacher = "teacher"
    volunteer = "volunteer"


class SignupStatus(str, enum.Enum):
    confirmed = "confirmed"
    waitlisted = "waitlisted"


class AvailabilitySource(str, enum.Enum):
    manual = "manual"
    google = "google"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(Enum(Role))
    google_refresh_token: Mapped[str | None] = mapped_column(String(512), default=None)
    google_access_token: Mapped[str | None] = mapped_column(String(2048), default=None)
    google_token_expiry: Mapped[datetime | None] = mapped_column(DateTime, default=None)

    @property
    def google_connected(self) -> bool:
        return self.google_refresh_token is not None

    slots: Mapped[list["Slot"]] = relationship(back_populates="teacher")
    signups: Mapped[list["Signup"]] = relationship(back_populates="volunteer")
    availabilities: Mapped[list["Availability"]] = relationship(
        back_populates="volunteer", cascade="all, delete-orphan"
    )


class Slot(Base):
    __tablename__ = "slots"

    id: Mapped[int] = mapped_column(primary_key=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(200))
    location: Mapped[str] = mapped_column(String(200), default="")
    day: Mapped[date] = mapped_column(Date)
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)
    capacity: Mapped[int] = mapped_column(Integer, default=5)
    min_size: Mapped[int] = mapped_column(Integer, default=3)

    teacher: Mapped[User] = relationship(back_populates="slots")
    signups: Mapped[list["Signup"]] = relationship(
        back_populates="slot", cascade="all, delete-orphan"
    )

    @property
    def confirmed_count(self) -> int:
        return sum(1 for s in self.signups if s.status == SignupStatus.confirmed)


class Signup(Base):
    __tablename__ = "signups"
    __table_args__ = (UniqueConstraint("slot_id", "volunteer_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    slot_id: Mapped[int] = mapped_column(ForeignKey("slots.id"))
    volunteer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    status: Mapped[SignupStatus] = mapped_column(Enum(SignupStatus))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    slot: Mapped[Slot] = relationship(back_populates="signups")
    volunteer: Mapped[User] = relationship(back_populates="signups")


class BusyBlock(Base):
    """A window when a volunteer is BUSY, from calendar sync. Used to point
    out concrete schedule conflicts on slots (free windows alone can't name
    the conflicting time)."""

    __tablename__ = "busy_blocks"

    id: Mapped[int] = mapped_column(primary_key=True)
    volunteer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    start: Mapped[datetime] = mapped_column(DateTime)
    end: Mapped[datetime] = mapped_column(DateTime)


class Availability(Base):
    """A window when a volunteer is FREE. Google sync stores the inverse of
    busy events as free windows within the synced range."""

    __tablename__ = "availabilities"

    id: Mapped[int] = mapped_column(primary_key=True)
    volunteer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    start: Mapped[datetime] = mapped_column(DateTime)
    end: Mapped[datetime] = mapped_column(DateTime)
    source: Mapped[AvailabilitySource] = mapped_column(
        Enum(AvailabilitySource), default=AvailabilitySource.manual
    )

    volunteer: Mapped[User] = relationship(back_populates="availabilities")

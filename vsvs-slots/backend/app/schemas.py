from datetime import date, datetime, time

from pydantic import BaseModel, EmailStr, Field

from .models import AvailabilitySource, Role, SignupStatus


class RegisterIn(BaseModel):
    name: str
    email: EmailStr
    password: str = Field(min_length=4)
    role: Role


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: int
    name: str
    email: str
    role: Role
    google_connected: bool = False

    model_config = {"from_attributes": True}


class TokenOut(BaseModel):
    token: str
    user: UserOut


class SlotIn(BaseModel):
    title: str
    location: str = ""
    day: date
    start_time: time
    end_time: time
    capacity: int = Field(default=5, ge=1)
    min_size: int = Field(default=3, ge=1)


class SignupOut(BaseModel):
    id: int
    slot_id: int
    status: SignupStatus
    volunteer: UserOut

    model_config = {"from_attributes": True}


class SlotOut(BaseModel):
    id: int
    teacher: UserOut
    title: str
    location: str
    day: date
    start_time: time
    end_time: time
    capacity: int
    min_size: int
    confirmed_count: int
    signups: list[SignupOut]
    volunteer_is_free: bool | None = None
    my_status: SignupStatus | None = None
    conflicts: list[str] = []

    model_config = {"from_attributes": True}


class AvailabilityIn(BaseModel):
    start: datetime
    end: datetime


class AvailabilityOut(BaseModel):
    id: int
    start: datetime
    end: datetime
    source: AvailabilitySource

    model_config = {"from_attributes": True}


class BusyBlocksIn(BaseModel):
    """Google Calendar sync payload (local stand-in for the OAuth free/busy
    API): the synced range plus the busy events inside it."""

    range_start: datetime
    range_end: datetime
    busy: list[AvailabilityIn] = []


class ReshuffleReport(BaseModel):
    moved: list[str]
    promoted: list[str]
    still_waitlisted: list[str]
    placed_total: int

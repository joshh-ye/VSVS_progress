from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

from .models import AvailabilitySource, Role, SignupStatus

# ---------------------------------------------------------------- auth


class StudentRegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8)
    confirm_password: str
    willing_to_be_team_leader: bool = False


class TeacherRegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8)
    confirm_password: str
    passcode: str = Field(min_length=1)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: int
    name: str
    email: str
    role: Role
    willing_to_be_team_leader: bool = False
    google_connected: bool = False
    calendar_updated_at: datetime | None = None
    calendar_source: AvailabilitySource | None = None
    availability_confirmed_at: datetime | None = None

    model_config = {"from_attributes": True}


class TokenOut(BaseModel):
    token: str
    user: UserOut


# ---------------------------------------------------------------- sections

AvailabilityState = Literal["available", "conflict", "unknown"]
SectionStatus = Literal["assigned", "waitlisted", "conflict", "full", "available", "unknown"]


class SectionIn(BaseModel):
    school: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    location: str = ""
    notes: str = ""
    day: date
    start_time: time
    end_time: time
    # Classes take 3–6 volunteers.
    capacity: int = Field(default=6, ge=3, le=6)
    min_size: int = Field(default=3, ge=1, le=6)


class PersonOut(BaseModel):
    """Name + email. Only ever returned to control/teacher views."""

    id: int
    name: str
    email: str
    willing_to_be_team_leader: bool = False

    model_config = {"from_attributes": True}


class SectionOut(BaseModel):
    """Student-safe view of a section: counts and the student's own status,
    never other students' names or emails (except the team leader's name,
    which students need to know)."""

    id: int
    school: str
    name: str
    location: str
    notes: str
    teacher_name: str
    day: date
    start_time: time
    end_time: time
    capacity: int
    assigned_count: int
    waitlist_count: int
    open_spots: int
    team_leader_name: str | None = None
    # Student-specific fields (None for non-students)
    my_status: SignupStatus | None = None
    availability: AvailabilityState | None = None
    conflicts: list[str] = []
    status: SectionStatus | None = None
    i_am_team_leader: bool = False


class SignupDetailOut(BaseModel):
    id: int
    status: SignupStatus
    locked: bool
    created_at: datetime
    student: PersonOut

    model_config = {"from_attributes": True}


class SectionDetailOut(BaseModel):
    """Control/teacher view: everything, including names and emails."""

    id: int
    school: str
    name: str
    location: str
    notes: str
    teacher: PersonOut
    day: date
    start_time: time
    end_time: time
    capacity: int
    min_size: int
    assigned_count: int
    waitlist_count: int
    open_spots: int
    team_leader: PersonOut | None = None
    assigned: list[SignupDetailOut] = []
    waitlist: list[SignupDetailOut] = []
    fill_status: Literal["filled", "needs", "empty"]
    excluded: bool = False
    excluded_reason: str | None = None


class CandidateGroupOut(BaseModel):
    """Control view of one classroom's still-unresolved day options."""

    candidate_group: str
    candidates: list[SectionDetailOut]


# ---------------------------------------------------------------- availability


class AvailabilityIn(BaseModel):
    start: datetime
    end: datetime


class AvailabilityOut(BaseModel):
    id: int
    start: datetime
    end: datetime
    source: AvailabilitySource

    model_config = {"from_attributes": True}


class BusyOut(BaseModel):
    id: int
    start: datetime
    end: datetime
    title: str

    model_config = {"from_attributes": True}


class BusyBlocksIn(BaseModel):
    """Programmatic calendar sync payload: a range plus the busy events
    inside it. Kept for API/Postman use; the UI uses .ics upload or the
    live Google sync."""

    range_start: datetime
    range_end: datetime
    busy: list[AvailabilityIn] = []


class CalendarImportOut(BaseModel):
    events_parsed: int
    busy_blocks: int
    free_windows_created: int
    range_start: datetime
    range_end: datetime
    calendar_updated_at: datetime
    available_opportunities: int


class AvailabilitySummaryOut(BaseModel):
    calendar_updated_at: datetime | None
    calendar_source: AvailabilitySource | None
    availability_confirmed_at: datetime | None
    busy_count: int
    free_count: int
    available_opportunities: int
    total_opportunities: int
    busy: list[BusyOut]
    free: list[AvailabilityOut]


# ---------------------------------------------------------------- student summary


class StepsOut(BaseModel):
    account: bool = True
    calendar: bool
    availability: bool
    signup: bool
    assignment: bool


class StudentSummaryOut(BaseModel):
    user: UserOut
    steps: StepsOut
    next_step: Literal["calendar", "availability", "signup", "assignment", "done"]
    busy_count: int
    available_opportunities: int
    total_opportunities: int
    assignments: list[SectionOut]
    waitlisted: list[SectionOut]


# ---------------------------------------------------------------- control


class MatchingClassSize(BaseModel):
    school: str
    name: str
    teacher: str
    low_priority: bool
    before: int
    after: int
    reopened: bool
    closed: bool = False


class MatchingReport(BaseModel):
    moved: list[str]
    promoted: list[str]
    still_waitlisted: list[str]
    placed_total: int
    reopened: list[str] = []
    closed: list[str] = []
    placed_by_calendar: list[str] = []
    classes: list[MatchingClassSize] = []
    dry_run: bool = False


class ControlSummaryOut(BaseModel):
    students: int
    sections: int
    assigned: int
    unassigned: int
    unfilled_positions: int
    waitlisted: int
    sections_without_leader: int
    teachers: int
    calendars_imported: int


class StudentRowOut(BaseModel):
    id: int
    name: str
    email: str
    willing_to_be_team_leader: bool
    calendar_updated_at: datetime | None
    availability_confirmed_at: datetime | None
    assigned_section_ids: list[int]
    waitlisted_section_ids: list[int]
    leads_section_ids: list[int]


class StudentEditIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr


class StudentEmailIn(BaseModel):
    # None means "every student with no sign-up at all (no assigned or
    # waitlisted section)".
    student_ids: list[int] | None = None


class StudentEmailResult(BaseModel):
    id: int
    name: str
    email: str
    sent: bool
    detail: str


class TeacherAuthIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    school: str = ""
    passcode: str | None = Field(default=None, min_length=4, max_length=64)


class PasscodeResetIn(BaseModel):
    passcode: str | None = Field(default=None, min_length=4, max_length=64)


class TeacherAuthOut(BaseModel):
    id: int
    name: str
    email: str
    school: str
    active: bool
    created_at: datetime
    activated: bool
    activated_user_id: int | None
    # The activated account's low-priority flag (see User.low_priority).
    low_priority: bool = False
    # Only returned right after creation / reset so control can hand it over.
    passcode: str | None = None


class TeacherEmailIn(BaseModel):
    # None means "all active teacher authorizations".
    auth_ids: list[int] | None = None


class TeacherEmailResult(BaseModel):
    id: int
    name: str
    email: str
    sent: bool
    detail: str


class TeacherBroadcastIn(BaseModel):
    # None means "every active teacher authorization".
    auth_ids: list[int] | None = None
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)


class EmailTemplateIn(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)


class CampaignDraftIn(BaseModel):
    # Unsaved edits to preview with; None means "use the saved template".
    subject: str | None = None
    body: str | None = None


class CampaignSendIn(BaseModel):
    ids: list[int]
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)


class CampaignRecipientOut(BaseModel):
    id: int
    name: str
    email: str
    note: str
    subject: str
    text: str


class CampaignPreviewOut(BaseModel):
    key: str
    title: str
    subject: str
    body: str
    is_default: bool
    placeholders: dict[str, str]
    recipients: list[CampaignRecipientOut]


class EmailTemplateOut(EmailTemplateIn):
    key: str
    is_default: bool


class AutoTeamLeadersIn(BaseModel):
    # Students picked first (at random among them) when assigned to a class.
    priority_emails: list[str] = []
    # False leaves classes that already have a leader alone.
    replace_existing: bool = False


class AutoTeamLeaderResult(BaseModel):
    section_name: str
    school: str
    leader: str | None
    reason: str


class ExcludeClassIn(BaseModel):
    excluded: bool
    reason: Literal["manual", "low_volume"] = "manual"


class ExcludeResult(BaseModel):
    school: str
    section_name: str
    teacher: str
    # True when the class is empty but kept open as the teacher's last one.
    kept: bool = False


class TeamLeaderIn(BaseModel):
    student_id: int | None  # None clears the leader


class ManualAssignIn(BaseModel):
    student_id: int
    status: SignupStatus = SignupStatus.assigned

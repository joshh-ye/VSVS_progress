from datetime import timedelta, datetime
from .classroom import Classroom, WEEKDAYS


class Schedule:
    """A volunteer's availability as a set of 15-minute slots per weekday.

    raw_schedule is the list of availability cells from the sign-up form, one
    per 15-minute block starting at first_time ("7:15"), each holding the days
    the volunteer is free in that block ("Monday, Wednesday" or "").
    """

    SLOT_MINUTES = 15

    def __init__(self, raw_schedule: list, first_time: str = "7:15") -> None:
        self.first_time = datetime.strptime(first_time, "%H:%M")
        self.slot = timedelta(minutes=self.SLOT_MINUTES)
        self.slots = {day: set() for day in WEEKDAYS}

        current = self.first_time
        for cell in raw_schedule:
            for day in (cell or "").split(","):
                day = day.strip()
                if day in self.slots:
                    self.slots[day].add(current)
            current += self.slot
        self.last_time = current

    # --- per-day views kept for the report writer (sorted start times) ---
    @property
    def Monday(self):
        return sorted(self.slots["Monday"])

    @property
    def Tuesday(self):
        return sorted(self.slots["Tuesday"])

    @property
    def Wednesday(self):
        return sorted(self.slots["Wednesday"])

    @property
    def Thursday(self):
        return sorted(self.slots["Thursday"])

    def total_slots(self) -> int:
        return sum(len(s) for s in self.slots.values())

    def _align_down(self, moment: datetime) -> datetime:
        offset = (moment - self.first_time).total_seconds() // 60
        offset -= offset % self.SLOT_MINUTES
        return self.first_time + timedelta(minutes=offset)

    def _align_up(self, moment: datetime) -> datetime:
        aligned = self._align_down(moment)
        return aligned if aligned == moment else aligned + self.slot

    def can_make_class(self, classroom: Classroom, weekday: str = None) -> bool:
        """True if every 15-minute slot from (class start - travel) to (class end + travel)
        is marked available on the given weekday (defaults to the classroom's current day)."""

        weekday = weekday or classroom.weekday
        day_slots = self.slots.get(weekday)
        if not day_slots:
            return False

        start, end = classroom.required_window()
        current = self._align_down(start)
        end = self._align_up(end)
        if current < self.first_time or end > self.last_time:
            return False
        while current < end:
            if current not in day_slots:
                return False
            current += self.slot
        return True

    def can_make_class_any_day(self, classroom: Classroom) -> list:
        """The classroom's candidate weekdays on which this schedule works."""
        return [day for day in classroom.candidate_days() if self.can_make_class(classroom, day)]

    def explain_mismatch(self, classroom: Classroom, weekday: str = None):
        """Diagnostic helper: None if the schedule works, otherwise a short reason."""

        weekday = weekday or classroom.weekday
        if self.can_make_class(classroom, weekday):
            return None
        if not self.slots.get(weekday):
            return f"no availability on {weekday}"
        start, end = classroom.required_window()
        return (f"available on {weekday} but not free for the whole "
                f"{start.strftime('%I:%M %p')}-{end.strftime('%I:%M %p')} window (class + travel)")

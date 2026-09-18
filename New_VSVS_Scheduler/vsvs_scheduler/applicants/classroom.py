from datetime import datetime, timedelta
from .teacher import Teacher

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday"]


class Classroom:
    # Travel buffer (minutes) a volunteer must be free before the class starts
    # and after it ends. Set once by the Scheduler from its configuration.
    travel_before = 0
    travel_after = 0

    def __init__(self, group_number: int, teacher: Teacher, start_time: str, end_time: str, weekdays: list):
        """
        Classroom object that holds information about one class period (= one VSVS team).

        group_number: group number of the classroom
        teacher: teacher object
        start_time: time the class starts ('%I:%M:%S %p')
        end_time: time the class ends
        weekdays: teacher's weekdays in order of preference (blanks allowed)
        """
        self.group_number = group_number
        self.teacher = teacher

        self.weekdays = list(weekdays)
        self.weekday_idx = 0
        self.weekday = self.candidate_days()[0] if self.candidate_days() else ""

        self.volunteers = []
        self.possible_volunteers = 0
        self.possible_partner_groups = 0
        self.team_leader = False

        self.start_time = datetime.strptime(start_time, '%I:%M:%S %p')
        self.end_time = datetime.strptime(end_time, '%I:%M:%S %p')

    def candidate_days(self) -> list:
        """Valid weekdays in preference order, blanks and duplicates removed."""
        seen = []
        for day in self.weekdays:
            if day in WEEKDAYS and day not in seen:
                seen.append(day)
        return seen

    def day_rank(self, weekday: str) -> int:
        """0 for the teacher's first choice, 1 for the second, ..."""
        days = self.candidate_days()
        return days.index(weekday) if weekday in days else len(days)

    def teacher_key(self) -> str:
        """Identifies the teacher so all of their teams can be scheduled on one day."""
        return (self.teacher.email or "").strip().lower() or self.teacher.name.strip().lower()

    def required_window(self):
        """(start, end) a volunteer must be free for, including travel time."""
        return (self.start_time - timedelta(minutes=self.travel_before),
                self.end_time + timedelta(minutes=self.travel_after))

    def duration(self):
        """Duration of the class in minutes, including travel time."""
        start, end = self.required_window()
        return (end - start).total_seconds() / 60

    def class_minutes(self):
        return (self.end_time - self.start_time).total_seconds() / 60

    def set_weekday(self, weekday: str):
        self.weekday = weekday
        self.weekday_idx = self.day_rank(weekday)

    def assign_volunteer(self, volunteer):
        """Assigns volunteer to the classroom and updates the volunteer's group number and leader status."""

        self.volunteers.append(volunteer)
        volunteer.group_number = self.group_number
        if not self.team_leader and volunteer.leader_app:
            self.team_leader = True
            volunteer.assigned_leader = True

    def unassign_volunteers(self):
        """Unassigns all volunteers from the classroom."""

        for volunteer in self.volunteers:
            volunteer.group_number = -1
            volunteer.assigned_leader = False
            volunteer.possible_classrooms = 0
        self.volunteers = []
        self.team_leader = False

    def change_to_next_preferred_day(self):
        """Changes the weekday to the next preferred day, if there is one."""
        days = self.candidate_days()
        if self.weekday_idx + 1 < len(days):
            self.set_weekday(days[self.weekday_idx + 1])

    def __repr__(self):
        return (f"{self.teacher.name} at {self.teacher.school} on {self.weekday} "
                f"({self.start_time.strftime('%I:%M %p')} - {self.end_time.strftime('%I:%M %p')})")

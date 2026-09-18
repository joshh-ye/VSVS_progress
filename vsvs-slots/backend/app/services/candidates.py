"""Candidate-day sections: when a classroom has more than one workable
weekday, publish one ordinary, signable section per option (same
candidate_group) instead of guessing. Real student sign-up demand — not a
human pick — decides which day the classroom actually keeps.
"""

import uuid
from datetime import date, time, timedelta

from sqlalchemy.orm import Session

from ..models import ClassSection
from .matching import run_matching

SEMESTER_END = date(2026, 11, 3)


def _weekly_series(first_day: date, semester_end: date) -> list[date]:
    """Every 7 days after (and including) first_day, up to semester_end."""
    out = []
    d = first_day
    while d <= semester_end:
        out.append(d)
        d += timedelta(days=7)
    return out


def create_candidate_group(
    db: Session,
    teacher_id: int,
    school: str,
    name: str,
    location: str,
    notes: str,
    day_options: list[date],
    start_time: time,
    end_time: time,
    capacity: int,
    min_size: int,
) -> list[ClassSection]:
    """One ClassSection per day option, sharing a candidate_group. If there's
    only one option, skip the candidate machinery and commit the full weekly
    series immediately (nothing to resolve)."""
    if len(day_options) <= 1:
        day = day_options[0] if day_options else None
        if day is None:
            return []
        sections = []
        for d in _weekly_series(day, SEMESTER_END):
            s = ClassSection(
                teacher_id=teacher_id, school=school, name=name, location=location, notes=notes,
                day=d, start_time=start_time, end_time=end_time, capacity=capacity, min_size=min_size,
            )
            db.add(s)
            sections.append(s)
        return sections

    group = str(uuid.uuid4())
    sections = []
    for rank, d in enumerate(day_options, start=1):
        s = ClassSection(
            teacher_id=teacher_id, school=school, name=name, location=location, notes=notes,
            day=d, start_time=start_time, end_time=end_time, capacity=capacity, min_size=min_size,
            is_candidate=True, candidate_group=group, candidate_rank=rank,
        )
        db.add(s)
        sections.append(s)
    return sections


def find_resolvable_groups(db: Session, within_days: int) -> list[str]:
    """candidate_group ids whose earliest candidate date is within `within_days`."""
    cutoff = date.today() + timedelta(days=within_days)
    rows = (
        db.query(ClassSection.candidate_group, ClassSection.day)
        .filter(ClassSection.is_candidate.is_(True))
        .all()
    )
    earliest: dict[str, date] = {}
    for group, day in rows:
        if group is None:
            continue
        if group not in earliest or day < earliest[group]:
            earliest[group] = day
    return [g for g, d in earliest.items() if d <= cutoff]


def resolve_candidate_group(db: Session, candidate_group: str) -> ClassSection | None:
    """Pick the candidate with the most real sign-up demand (assigned +
    waitlisted, i.e. every Signup row); ties go to the lowest candidate_rank
    (the teacher's stated preference order). Commits the winner's full weekly
    series, deletes the losers (cascading their signups; run_matching then
    re-homes anyone displaced), and returns the winner."""
    candidates = (
        db.query(ClassSection)
        .filter(ClassSection.candidate_group == candidate_group, ClassSection.is_candidate.is_(True))
        .all()
    )
    if not candidates:
        return None

    winner = max(candidates, key=lambda s: (len(s.signups), -s.candidate_rank))

    for d in _weekly_series(winner.day, SEMESTER_END)[1:]:
        db.add(ClassSection(
            teacher_id=winner.teacher_id, school=winner.school, name=winner.name,
            location=winner.location, notes=winner.notes, day=d,
            start_time=winner.start_time, end_time=winner.end_time,
            capacity=winner.capacity, min_size=winner.min_size,
        ))

    winner.is_candidate = False
    winner.candidate_group = None
    winner.candidate_rank = None

    for loser in candidates:
        if loser.id != winner.id:
            db.delete(loser)

    db.commit()
    run_matching(db)
    return winner

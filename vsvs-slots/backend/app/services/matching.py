"""Matching engine.

Solves student placement as bipartite matching with class capacities
(equivalent to max-flow) instead of a greedy pass. The unit is a weekly
class (all its visits together), not a single visit. When a class fills up,
a waitlisted student can still be placed if some assigned student in that
class can be moved to another class they are free for — that is exactly
an augmenting path, and this finds them recursively.

Current assignments seed the initial matching, so the algorithm only moves
people when a move creates room for someone otherwise unplaceable.

Manual assignments (Signup.locked) are fixed points: they are seeded first
and never relocated, which is what makes control-side overrides safe.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Availability, ClassSection, Signup, SignupStatus, User


def student_free_for(availabilities: list[Availability], section: ClassSection) -> bool:
    start = datetime.combine(section.day, section.start_time)
    end = datetime.combine(section.day, section.end_time)
    return any(a.start <= start and a.end >= end for a in availabilities)


def _try_place(
    student_id: int,
    edges: dict[int, list[tuple]],
    load: dict[tuple, int],
    capacity: dict[tuple, int],
    assignment: dict[int, tuple],
    locked: set[int],
    visited: set[tuple],
) -> bool:
    """Find an augmenting path placing student_id, possibly relocating others.
    Keys are weekly classes (see series_key)."""
    for section_id in edges.get(student_id, []):
        if section_id in visited:
            continue
        visited.add(section_id)
        if load[section_id] < capacity[section_id]:
            assignment[student_id] = section_id
            load[section_id] += 1
            return True
        # Section is full: try to relocate one of its (movable) occupants.
        for other, s in list(assignment.items()):
            if s != section_id or other in locked:
                continue
            load[section_id] -= 1
            del assignment[other]
            if _try_place(other, edges, load, capacity, assignment, locked, visited):
                assignment[student_id] = section_id
                load[section_id] += 1
                return True
            assignment[other] = section_id
            load[section_id] += 1
    return False


def series_key(section: ClassSection) -> tuple:
    """Which weekly class a section belongs to. A class meets every week as
    one row per visit (same teacher + name, see import_schedule.py); the
    class, not the single visit, is what a student is placed in. An
    unresolved candidate row stands alone — its siblings are alternative
    days, not further visits."""
    if section.is_candidate:
        return ("candidate", section.id)
    return (section.teacher_id, section.name)


def run_matching(db: Session) -> dict:
    """Recompute assignments. Only ever called explicitly by control (the
    "run matching" action) — nothing in the student/teacher routes triggers
    this automatically, so a sign-up or a section edit never assigns anyone
    on its own. Students are emailed about their section separately, when
    control decides to (see /control/students/email/assignments).

    Each student is placed in at most one weekly class and holds a seat on
    every upcoming visit of it. Visits that already happened are left as
    they are. Excluded classes are skipped: their sign-ups stay, as
    waitlist entries, and their students are placed elsewhere if possible."""
    today = datetime.now().date()
    upcoming = db.query(ClassSection).filter(ClassSection.day >= today).all()
    sections = [s for s in upcoming if not s.excluded]
    section_ids = {s.id for s in sections}
    excluded_ids = {s.id for s in upcoming if s.excluded}
    all_signups = db.query(Signup).all()
    signups = [su for su in all_signups if su.section_id in section_ids]
    parked = [su for su in all_signups if su.section_id in excluded_ids]

    visits: dict[tuple, list[ClassSection]] = {}
    for s in sections:
        visits.setdefault(series_key(s), []).append(s)
    for v in visits.values():
        v.sort(key=lambda s: s.day)
    key_of = {s.id: series_key(s) for s in sections}
    # A class's seat count is its tightest visit.
    capacity = {k: min(s.capacity for s in v) for k, v in visits.items()}
    load: dict[tuple, int] = {k: 0 for k in visits}

    student_ids = {su.student_id for su in signups} | {su.student_id for su in parked}
    students = db.query(User).filter(User.id.in_(student_ids)).all() if student_ids else []
    avail = {
        v.id: db.query(Availability).filter(Availability.volunteer_id == v.id).all()
        for v in students
    }
    wanted: dict[int, set[tuple]] = {}
    for su in signups:
        wanted.setdefault(su.student_id, set()).add(key_of[su.section_id])

    order = sorted(visits, key=lambda k: (visits[k][0].day, visits[k][0].start_time, str(k)))
    edges: dict[int, list[tuple]] = {}
    for v in students:
        # A student may be moved to any class they are free for on every
        # visit, not just ones they requested — that is the point of
        # reshuffling. Classes they explicitly requested count as free even
        # without calendar data (the request is the availability claim).
        requested = wanted.get(v.id, set())
        a = avail.get(v.id, [])
        edges[v.id] = [
            k for k in order if k in requested or all(student_free_for(a, s) for s in visits[k])
        ]
        # Prefer explicitly requested classes so stable choices win.
        edges[v.id].sort(key=lambda k: k not in requested)

    # Seed: locked (manual) assignments first — they are immovable — then
    # current automatic assignments for stability.
    assignment: dict[int, tuple] = {}
    locked: set[int] = set()
    for su in signups:
        if su.locked and su.status == SignupStatus.assigned and su.student_id not in assignment:
            k = key_of[su.section_id]
            assignment[su.student_id] = k
            load[k] += 1
            locked.add(su.student_id)
    for su in signups:
        if su.status == SignupStatus.assigned and su.student_id not in assignment:
            k = key_of[su.section_id]
            if load[k] < capacity[k]:
                assignment[su.student_id] = k
                load[k] += 1

    before = dict(assignment)
    unplaced = [v.id for v in students if v.id not in assignment]
    unplaced.sort(key=lambda vid: len(edges.get(vid, [])))  # most constrained first
    for vid in unplaced:
        _try_place(vid, edges, load, capacity, assignment, locked, set())

    # Write results back to signup rows: a seat on every visit of the
    # student's class, waitlisted everywhere else.
    names = {v.id: v.name for v in students}

    def label(k: tuple) -> str:
        first, n = visits[k][0], len(visits[k])
        when = f"{first.day:%A}s {first.start_time:%-I:%M %p}" if n > 1 else f"{first.day:%b %-d} {first.start_time:%-I:%M %p}"
        return f"{first.school} · {first.name} ({when}, {n} visit{'s' if n != 1 else ''})"

    moved, promoted, still_waitlisted = [], [], []

    by_student: dict[int, list[Signup]] = {v.id: [] for v in students}
    for su in signups:
        by_student.setdefault(su.student_id, []).append(su)
    for su in parked:
        su.status = SignupStatus.waitlisted
        su.locked = False

    for vid, sus in by_student.items():
        target = assignment.get(vid)
        if target is None:
            for su in sus:
                su.status = SignupStatus.waitlisted
            still_waitlisted.append(names[vid])
            continue
        have = {su.section_id for su in sus}
        for s in visits[target]:
            if s.id not in have:
                db.add(Signup(section_id=s.id, student_id=vid, status=SignupStatus.assigned, locked=vid in locked))
        for su in sus:
            mine = key_of[su.section_id] == target
            su.status = SignupStatus.assigned if mine else SignupStatus.waitlisted
            if vid in locked and mine:
                su.locked = True
        prev = before.get(vid)
        if prev is None:
            promoted.append(f"{names[vid]} → {label(target)}")
        elif prev != target:
            moved.append(f"{names[vid]}: {label(prev)} → {label(target)}")

    # A team leader who is no longer assigned to their section loses the role.
    for s in upcoming:
        if s.excluded:
            s.team_leader_id = None
    for s in sections:
        if s.team_leader_id is not None and assignment.get(s.team_leader_id) != key_of[s.id]:
            s.team_leader_id = None

    db.commit()
    return {
        "moved": moved,
        "promoted": promoted,
        "still_waitlisted": still_waitlisted,
        "placed_total": len(assignment),
    }


# Backwards-compatible alias used by older call sites / tests.
reshuffle = run_matching

"""Matching engine.

Solves student placement as bipartite matching with section capacities
(equivalent to max-flow) instead of a greedy pass. When a section fills up,
a waitlisted student can still be placed if some assigned student in that
section can be moved to another section they are free for — that is exactly
an augmenting path, and this finds them recursively.

Current assignments seed the initial matching, so the algorithm only moves
people when a move creates room for someone otherwise unplaceable.

Manual assignments (Signup.locked) are fixed points: they are seeded first
and never relocated, which is what makes control-side overrides safe.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Availability, ClassSection, Signup, SignupStatus, User
from . import notify


def student_free_for(availabilities: list[Availability], section: ClassSection) -> bool:
    start = datetime.combine(section.day, section.start_time)
    end = datetime.combine(section.day, section.end_time)
    return any(a.start <= start and a.end >= end for a in availabilities)


def _try_place(
    student_id: int,
    edges: dict[int, list[int]],
    load: dict[int, int],
    capacity: dict[int, int],
    assignment: dict[int, int],
    locked: set[int],
    visited: set[int],
) -> bool:
    """Find an augmenting path placing student_id, possibly relocating others."""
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


def run_matching(db: Session, seats_before: dict | None = None, notify_skip=frozenset()) -> dict:
    """Recompute assignments and email every student whose seat changed.
    `seats_before` (notify.seat_map) lets a caller that already removed a
    section describe the seats it destroyed; `notify_skip` lists students the
    caller emails itself."""
    if seats_before is None:
        seats_before = notify.seat_map(db)
    sections = db.query(ClassSection).all()
    signups = db.query(Signup).all()

    capacity = {s.id: s.capacity for s in sections}
    load: dict[int, int] = {s.id: 0 for s in sections}

    student_ids = {su.student_id for su in signups}
    students = db.query(User).filter(User.id.in_(student_ids)).all() if student_ids else []
    avail = {
        v.id: db.query(Availability).filter(Availability.volunteer_id == v.id).all()
        for v in students
    }
    wanted: dict[int, set[int]] = {}
    for su in signups:
        wanted.setdefault(su.student_id, set()).add(su.section_id)

    edges: dict[int, list[int]] = {}
    for v in students:
        # A student may be moved to any section they are free for, not just
        # ones they requested — that is the point of reshuffling. Sections
        # they explicitly requested count as free even without calendar data
        # (the request is the availability claim).
        requested = wanted.get(v.id, set())
        edges[v.id] = [
            s.id for s in sections if s.id in requested or student_free_for(avail.get(v.id, []), s)
        ]
        # Prefer explicitly requested sections so stable choices win.
        edges[v.id].sort(key=lambda sid: (sid not in requested, sid))

    # Seed: locked (manual) assignments first — they are immovable — then
    # current automatic assignments for stability.
    assignment: dict[int, int] = {}
    locked: set[int] = set()
    for su in signups:
        if su.locked and su.status == SignupStatus.assigned:
            assignment[su.student_id] = su.section_id
            load[su.section_id] += 1
            locked.add(su.student_id)
    for su in signups:
        if su.status == SignupStatus.assigned and su.student_id not in assignment:
            if load[su.section_id] < capacity[su.section_id]:
                assignment[su.student_id] = su.section_id
                load[su.section_id] += 1

    before = dict(assignment)
    unplaced = [v.id for v in students if v.id not in assignment]
    unplaced.sort(key=lambda vid: len(edges.get(vid, [])))  # most constrained first
    for vid in unplaced:
        _try_place(vid, edges, load, capacity, assignment, locked, set())

    # Write results back to signup rows.
    names = {v.id: v.name for v in students}
    labels = {s.id: f"{s.school} · {s.name} ({s.day:%b %-d} {s.start_time:%-I:%M %p})" for s in sections}
    moved, promoted, still_waitlisted = [], [], []

    by_student: dict[int, list[Signup]] = {}
    for su in signups:
        by_student.setdefault(su.student_id, []).append(su)

    for vid, sus in by_student.items():
        target = assignment.get(vid)
        if target is None:
            for su in sus:
                su.status = SignupStatus.waitlisted
            still_waitlisted.append(names[vid])
            continue
        if not any(su.section_id == target for su in sus):
            db.add(Signup(section_id=target, student_id=vid, status=SignupStatus.assigned))
        for su in sus:
            su.status = SignupStatus.assigned if su.section_id == target else SignupStatus.waitlisted
        prev = before.get(vid)
        if prev is None:
            promoted.append(f"{names[vid]} → {labels[target]}")
        elif prev != target:
            moved.append(f"{names[vid]}: {labels[prev]} → {labels[target]}")

    # A team leader who is no longer assigned to their section loses the role.
    for s in sections:
        if s.team_leader_id is not None and assignment.get(s.team_leader_id) != s.id:
            s.team_leader_id = None

    db.commit()
    notify.dispatch(notify.assignment_changes(db, seats_before, {sid: assignment.get(sid) for sid in set(seats_before) | set(assignment)}, notify_skip))
    return {
        "moved": moved,
        "promoted": promoted,
        "still_waitlisted": still_waitlisted,
        "placed_total": len(assignment),
    }


# Backwards-compatible alias used by older call sites / tests.
reshuffle = run_matching

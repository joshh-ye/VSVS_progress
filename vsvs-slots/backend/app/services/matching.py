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


def _placement(students, edges, capacity, seed, locked, phases):
    """Run augmenting-path placement from `seed`. `phases` is a list of
    per-class capacity caps applied in turn (each one ≤ the next); students
    already placed are never un-placed by a later phase, so seats won in an
    early phase are kept."""
    assignment = dict(seed)
    load = {k: 0 for k in capacity}
    for k in assignment.values():
        load[k] += 1
    for caps in phases:
        unplaced = [vid for vid in students if vid not in assignment]
        unplaced.sort(key=lambda vid: len(edges.get(vid, [])))  # most constrained first
        for vid in unplaced:
            _try_place(vid, edges, load, caps, assignment, locked, set())
    return assignment


def run_matching(db: Session, rebalance: bool = False, dry_run: bool = False) -> dict:
    """Recompute assignments. Only ever called explicitly by control (the
    "run matching" action) — nothing in the student/teacher routes triggers
    this automatically, so a sign-up or a section edit never assigns anyone
    on its own. Students are emailed about their section separately, when
    control decides to (see /control/students/email/assignments).

    Each student is placed in at most one weekly class and holds a seat on
    every upcoming visit of it. Visits that already happened are left as
    they are. Excluded classes are skipped: their sign-ups stay, as
    waitlist entries, and their students are placed elsewhere if possible.

    rebalance=True re-sorts everyone from scratch (only manual placements
    stay put), moving students only into classes they signed up for:
      1. every class of a regular teacher gets up to its minimum size,
      2. then those classes fill to capacity,
      3. only then do low-priority teachers' classes (User.low_priority)
         take the students left over.
    The minimum size is enforced: a class that would run below it is
    closed for low volume (one at a time, smallest first, low-priority
    teachers first; never one holding a manual placement) and its students
    re-placed. Regular teachers' low-volume-closed classes are reconsidered
    and reopen if they reach the minimum. Students whose every requested
    class closed are placed, as a last resort, in an open class they're
    free for by calendar.

    dry_run=True computes and reports everything, then rolls back."""
    today = datetime.now().date()
    upcoming = db.query(ClassSection).filter(ClassSection.day >= today).all()
    reopenable = {
        s.id for s in upcoming
        if rebalance and s.excluded and s.excluded_reason == "low_volume" and not s.teacher.low_priority
    }
    all_signups = [su for su in db.query(Signup).all() if su.section.day >= today]
    current = {
        su.student_id: series_key(su.section) for su in all_signups
        if su.status == SignupStatus.assigned and not su.section.excluded
    }
    avail_cache: dict[int, list[Availability]] = {}

    def avail_of(vid: int) -> list[Availability]:
        if vid not in avail_cache:
            avail_cache[vid] = db.query(Availability).filter(Availability.volunteer_id == vid).all()
        return avail_cache[vid]

    all_student_ids = {su.student_id for su in all_signups}
    students = db.query(User).filter(User.id.in_(all_student_ids)).all() if all_student_ids else []

    dropped: set[tuple] = set()
    for _ in range(500):
        sections = [s for s in upcoming if (not s.excluded or s.id in reopenable) and series_key(s) not in dropped]
        section_ids = {s.id for s in sections}
        signups = [su for su in all_signups if su.section_id in section_ids]
        parked = [su for su in all_signups if su.section_id not in section_ids]

        visits: dict[tuple, list[ClassSection]] = {}
        for s in sections:
            visits.setdefault(series_key(s), []).append(s)
        for v in visits.values():
            v.sort(key=lambda s: s.day)
        key_of = {s.id: series_key(s) for s in sections}
        # A class's seat count is its tightest visit.
        capacity = {k: min(s.capacity for s in v) for k, v in visits.items()}
        minimum = {k: min(capacity[k], min(s.min_size for s in v)) for k, v in visits.items()}

        wanted: dict[int, set[tuple]] = {}
        for su in signups:
            wanted.setdefault(su.student_id, set()).add(key_of[su.section_id])

        order = sorted(visits, key=lambda k: (visits[k][0].day, visits[k][0].start_time, str(k)))
        low = {k for k, v in visits.items() if v[0].teacher.low_priority}
        edges: dict[int, list[tuple]] = {}
        for v in students:
            requested = wanted.get(v.id, set())
            if rebalance:
                # Only classes the student asked for; regular teachers first.
                edges[v.id] = sorted((k for k in order if k in requested), key=lambda k: k in low)
                continue
            # A student may be moved to any class they are free for on every
            # visit, not just ones they requested — that is the point of
            # reshuffling. Classes they explicitly requested count as free even
            # without calendar data (the request is the availability claim).
            a = avail_of(v.id)
            edges[v.id] = [
                k for k in order if k in requested or all(student_free_for(a, s) for s in visits[k])
            ]
            # Prefer explicitly requested classes so stable choices win.
            edges[v.id].sort(key=lambda k: k not in requested)

        # Seed: locked (manual) assignments first — they are immovable — then,
        # unless rebalancing, current automatic assignments for stability.
        seed: dict[int, tuple] = {}
        load: dict[tuple, int] = {k: 0 for k in visits}
        locked: set[int] = set()
        for su in signups:
            if su.locked and su.status == SignupStatus.assigned and su.student_id not in seed:
                k = key_of[su.section_id]
                seed[su.student_id] = k
                load[k] += 1
                locked.add(su.student_id)
        if not rebalance:
            for su in signups:
                if su.status == SignupStatus.assigned and su.student_id not in seed:
                    k = key_of[su.section_id]
                    if load[k] < capacity[k]:
                        seed[su.student_id] = k
                        load[k] += 1
            phases = [capacity]
        else:
            regular_min = {k: 0 if k in low else minimum[k] for k in visits}
            regular_full = {k: 0 if k in low else capacity[k] for k in visits}
            phases = [regular_min, regular_full, capacity]

        before = dict(seed) if not rebalance else {vid: k for vid, k in current.items() if k in visits}
        assignment = _placement([v.id for v in students], edges, capacity, seed, locked, phases)

        n_in: dict[tuple, int] = {}
        for k in assignment.values():
            n_in[k] = n_in.get(k, 0) + 1
        if not rebalance:
            break
        # Enforce the minimum: close the weakest under-minimum class and redo.
        holds_manual = {seed[vid] for vid in locked}
        short = [
            k for k in visits
            if 0 < n_in.get(k, 0) < minimum[k] and k not in holds_manual
        ]
        if not short:
            break
        demand = {k: len({su.student_id for s in visits[k] for su in s.signups}) for k in short}
        dropped.add(min(short, key=lambda k: (k not in low, n_in[k], demand[k], str(k))))

    # Last resort for students whose every requested class closed: an open
    # class at or above its minimum with room, that they're free for.
    by_calendar: list[str] = []
    if rebalance:
        for v in students:
            if v.id in assignment:
                continue
            a = avail_of(v.id)
            for k in order:
                if n_in.get(k, 0) >= minimum[k] and n_in[k] < capacity[k] and all(student_free_for(a, s) for s in visits[k]):
                    assignment[v.id] = k
                    n_in[k] += 1
                    by_calendar.append(v.name)
                    break

    reopened = sorted(
        {k for k, v in visits.items() if v[0].id in reopenable and n_in.get(k, 0) > 0},
        key=lambda k: (visits[k][0].school, visits[k][0].name),
    )
    # Classes that were open but now close for falling under the minimum.
    closed_keys = {k for k in dropped if any(not s.excluded for s in upcoming if series_key(s) == k)}

    # Write results back to signup rows: a seat on every visit of the
    # student's class, waitlisted everywhere else.
    names = {v.id: v.name for v in students}

    def label(k: tuple) -> str:
        vs = sorted((s for s in upcoming if series_key(s) == k), key=lambda s: s.day)
        first, n = vs[0], len(vs)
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
        prev = before.get(vid, current.get(vid) if rebalance else None)
        if prev is None:
            promoted.append(f"{names[vid]} → {label(target)}")
        elif prev != target:
            moved.append(f"{names[vid]}: {label(prev)} → {label(target)}")

    # Reopen the closed classes that reached their minimum size; close the
    # open ones that fell under it.
    for k in reopened:
        for s in visits[k]:
            s.excluded, s.excluded_reason = False, None
    for s in upcoming:
        if series_key(s) in closed_keys:
            s.excluded, s.excluded_reason = True, "low_volume"

    # A team leader who is no longer assigned to their section loses the role.
    for s in upcoming:
        if s.excluded and s.team_leader_id is not None:
            s.team_leader_id = None
    for s in sections:
        if s.team_leader_id is not None and assignment.get(s.team_leader_id) != key_of[s.id]:
            s.team_leader_id = None

    # Class sizes after placement, for the report.
    classes = [
        {
            "school": visits[k][0].school,
            "name": visits[k][0].name,
            "teacher": visits[k][0].teacher.name,
            "low_priority": k in low,
            "before": sum(1 for v in current.values() if v == k) if rebalance else sum(1 for v in before.values() if v == k),
            "after": n_in.get(k, 0),
            "reopened": k in reopened,
            "closed": False,
        }
        for k in sorted(visits, key=lambda k: (visits[k][0].teacher.name, visits[k][0].name))
        if not (visits[k][0].id in reopenable and k not in reopened)
    ]
    for k in sorted(closed_keys, key=str):
        first = next(s for s in upcoming if series_key(s) == k)
        classes.append({
            "school": first.school, "name": first.name, "teacher": first.teacher.name,
            "low_priority": first.teacher.low_priority, "before": sum(1 for v in current.values() if v == k),
            "after": 0, "reopened": False, "closed": True,
        })

    if dry_run:
        db.rollback()
    else:
        db.commit()
    return {
        "moved": moved,
        "promoted": promoted,
        "still_waitlisted": still_waitlisted,
        "placed_total": len(assignment),
        "reopened": [label(k) for k in reopened],
        "closed": [label(k) for k in sorted(closed_keys, key=str)],
        "placed_by_calendar": by_calendar,
        "classes": classes,
        "dry_run": dry_run,
    }


# Backwards-compatible alias used by older call sites / tests.
reshuffle = run_matching

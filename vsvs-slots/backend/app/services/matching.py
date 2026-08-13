"""Reshuffle engine.

Solves volunteer placement as bipartite matching with slot capacities
(equivalent to max-flow) instead of a greedy pass. When a slot fills up,
a waitlisted volunteer can still be placed if some confirmed volunteer in
that slot can be moved to another slot they are free for — that is exactly
an augmenting path, and this finds them recursively.

Current confirmed signups seed the initial matching, so the algorithm only
moves people when a move creates room for someone otherwise unplaceable.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Availability, Signup, SignupStatus, Slot, User


def volunteer_free_for(availabilities: list[Availability], slot: Slot) -> bool:
    start = datetime.combine(slot.day, slot.start_time)
    end = datetime.combine(slot.day, slot.end_time)
    return any(a.start <= start and a.end >= end for a in availabilities)


def _try_place(
    vol_id: int,
    edges: dict[int, list[int]],
    slot_load: dict[int, int],
    capacity: dict[int, int],
    assignment: dict[int, int],
    visited_slots: set[int],
) -> bool:
    """Find an augmenting path placing vol_id, possibly relocating others."""
    for slot_id in edges.get(vol_id, []):
        if slot_id in visited_slots:
            continue
        visited_slots.add(slot_id)
        if slot_load[slot_id] < capacity[slot_id]:
            assignment[vol_id] = slot_id
            slot_load[slot_id] += 1
            return True
        # Slot is full: try to relocate one of its current occupants.
        for other, s in list(assignment.items()):
            if s != slot_id:
                continue
            slot_load[slot_id] -= 1
            del assignment[other]
            if _try_place(other, edges, slot_load, capacity, assignment, visited_slots):
                assignment[vol_id] = slot_id
                slot_load[slot_id] += 1
                return True
            assignment[other] = slot_id
            slot_load[slot_id] += 1
    return False


def reshuffle(db: Session) -> dict:
    slots = db.query(Slot).all()
    signups = db.query(Signup).all()

    capacity = {s.id: s.capacity for s in slots}
    slot_load: dict[int, int] = {s.id: 0 for s in slots}

    # Every volunteer with any signup wants a seat; edges = slots whose full
    # window fits inside one of their free windows.
    vol_ids = {su.volunteer_id for su in signups}
    volunteers = db.query(User).filter(User.id.in_(vol_ids)).all() if vol_ids else []
    avail = {
        v.id: db.query(Availability).filter(Availability.volunteer_id == v.id).all()
        for v in volunteers
    }
    edges: dict[int, list[int]] = {}
    wanted: dict[int, set[int]] = {}
    for su in signups:
        wanted.setdefault(su.volunteer_id, set()).add(su.slot_id)
    for v in volunteers:
        # A volunteer may be moved to any slot they are free for, not just
        # ones they clicked — that is the whole point of reshuffling. Slots
        # they explicitly signed up for count as free even without
        # availability data (the click is the availability claim).
        edges[v.id] = [
            s.id
            for s in slots
            if s.id in wanted.get(v.id, set()) or volunteer_free_for(avail.get(v.id, []), s)
        ]
        # Prefer explicitly chosen slots first so stable choices win.
        edges[v.id].sort(key=lambda sid: (sid not in wanted.get(v.id, set()), sid))

    # Seed with current confirmed assignments (stability), then augment for
    # everyone unplaced, most-constrained first.
    assignment: dict[int, int] = {}
    for su in signups:
        if su.status == SignupStatus.confirmed and su.volunteer_id not in assignment:
            if slot_load[su.slot_id] < capacity[su.slot_id]:
                assignment[su.volunteer_id] = su.slot_id
                slot_load[su.slot_id] += 1

    before = dict(assignment)
    unplaced = [v.id for v in volunteers if v.id not in assignment]
    unplaced.sort(key=lambda vid: len(edges.get(vid, [])))
    for vid in unplaced:
        _try_place(vid, edges, slot_load, capacity, assignment, set())

    # Write results back to signup rows.
    names = {v.id: v.name for v in volunteers}
    slot_titles = {s.id: f"{s.title} {s.day} {s.start_time:%H:%M}" for s in slots}
    moved, promoted, still_waitlisted = [], [], []

    by_vol: dict[int, list[Signup]] = {}
    for su in signups:
        by_vol.setdefault(su.volunteer_id, []).append(su)

    for vid, sus in by_vol.items():
        target = assignment.get(vid)
        if target is None:
            for su in sus:
                su.status = SignupStatus.waitlisted
            still_waitlisted.append(names[vid])
            continue
        if not any(su.slot_id == target for su in sus):
            db.add(Signup(slot_id=target, volunteer_id=vid, status=SignupStatus.confirmed))
        for su in sus:
            su.status = (
                SignupStatus.confirmed if su.slot_id == target else SignupStatus.waitlisted
            )
        prev = before.get(vid)
        if prev is None:
            promoted.append(f"{names[vid]} → {slot_titles[target]}")
        elif prev != target:
            moved.append(f"{names[vid]}: {slot_titles[prev]} → {slot_titles[target]}")

    db.commit()
    return {
        "moved": moved,
        "promoted": promoted,
        "still_waitlisted": still_waitlisted,
        "placed_total": len(assignment),
    }

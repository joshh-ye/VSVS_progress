"""VSVS team matcher.

Inputs are one Classroom per class period (policy: every period a teacher
lists is its own team), a list of Volunteers, and optional partner requests.

The matcher works in two layers:

1. Day choice. Each teacher ranks the weekdays they want teams to come, and
   all of a teacher's teams go on the same day (their ranking is per teacher,
   and schools ask for all VSVS teams on one day). The scheduler searches over
   the per-teacher day choices with coordinate descent from several starting
   points and keeps the choice that places the most volunteers.

2. Placement. Given the days, teams are opened most-constrained-first: the
   class with the smallest pool of still-unplaced volunteers that can still
   reach the minimum team size is filled first, using the volunteers with the
   fewest alternatives. Then leftovers are topped up into open teams, chains
   of moves free room for stranded volunteers, and members of oversize teams
   are borrowed to open additional teams.

A volunteer only counts as placed if their team reaches the minimum size.
"""

import random
from applicants.classroom import Classroom
from applicants.volunteer import Volunteer
from applicants.partners import Partners
from volunteer_data_uploader import VolunteerDataUploader
from class_data_uploader import ClassDataUploader
from partner_data_uploader import PartnerDataUploader


class Unit:
    """A partner group, or a single volunteer, that must be placed together."""

    def __init__(self, members: list, partner_group: Partners = None):
        self.members = members
        self.size = len(members)
        self.leader = any(m.leader_app for m in members)
        self.partner_group = partner_group
        self.feasible = {}  # class index -> set of weekdays that work for every member
        self.singles = []   # for a partner group: one Unit per member, used if the group cannot be placed together

    def __repr__(self):
        return ", ".join(str(m) for m in self.members)


class Scheduler:
    def __init__(self, individuals_path: str = None, classrooms_path: str = None, partners_path: str = None,
                 travel_before: int = 15, travel_after: int = 15,
                 max_team_size: int = 5, min_team_size: int = 3,
                 same_day_per_teacher: bool = True, restarts: int = 6, seed: int = 0):
        """Scheduler object that holds the volunteers, classrooms and configuration.

        travel_before / travel_after: minutes a volunteer must be free around the class.
        same_day_per_teacher: schedule all of a teacher's teams on one weekday.
        restarts: number of starting points for the day-choice search.
        """

        Classroom.travel_before = travel_before
        Classroom.travel_after = travel_after
        self.travel_before = travel_before
        self.travel_after = travel_after

        self.individuals: list[Volunteer] = VolunteerDataUploader(individuals_path).applicants
        self.classrooms: list[Classroom] = ClassDataUploader(classrooms_path).applicants
        self.partners: list[Partners] = PartnerDataUploader(self.individuals, partners_path).applicants

        self.max_size = max_team_size
        self.min_size = min_team_size
        self.same_day_per_teacher = same_day_per_teacher
        self.restarts = restarts
        self.rng = random.Random(seed)

        self.units = self._build_units()
        self.unassigned_partners = []
        self.incomplete_classrooms = []
        self.day_choice = {}

    # ------------------------------------------------------------------ setup

    def _build_units(self) -> list:
        claimed = set()
        units = []
        for group in self.partners:
            members = [m for m in group.members if m not in claimed]
            if len(members) > 1:
                units.append(Unit(members, group))
                claimed.update(members)
        for volunteer in self.individuals:
            if volunteer not in claimed:
                units.append(Unit([volunteer]))

        def compute_feasible(unit):
            for idx, classroom in enumerate(self.classrooms):
                days = set(classroom.candidate_days())
                for member in unit.members:
                    days &= set(member.availability.can_make_class_any_day(classroom))
                    if not days:
                        break
                if days:
                    unit.feasible[idx] = days

        for unit in units:
            compute_feasible(unit)
            if unit.size > 1:
                unit.singles = [Unit([m]) for m in unit.members]
                for single in unit.singles:
                    compute_feasible(single)
        return units

    def _day_groups(self) -> list:
        """Lists of class indices that must share a weekday, with their candidate days."""
        groups = []
        if self.same_day_per_teacher:
            by_teacher = {}
            for idx, classroom in enumerate(self.classrooms):
                by_teacher.setdefault(classroom.teacher_key(), []).append(idx)
            members = list(by_teacher.values())
        else:
            members = [[idx] for idx in range(len(self.classrooms))]

        for idxs in members:
            days = None
            for idx in idxs:
                candidate = self.classrooms[idx].candidate_days()
                days = candidate if days is None else [d for d in days if d in candidate]
            if not days:  # inconsistent preferences between a teacher's rows: fall back to the first class
                days = self.classrooms[idxs[0]].candidate_days()
            groups.append((idxs, days))
        return groups

    # ------------------------------------------------------------- placement

    def _solve(self, class_days: list, shuffle: bool = False) -> dict:
        """Place units given a weekday per class. Returns {unit: class index}."""

        n_classes = len(self.classrooms)
        active = list(self.units)
        pools = [[u for u in active if class_days[c] in u.feasible.get(c, ())] for c in range(n_classes)]
        options = {u: [c for c in range(n_classes) if class_days[c] in u.feasible.get(c, ())] for u in active}
        if shuffle:
            for pool in pools:
                self.rng.shuffle(pool)

        def activate(unit):
            active.append(unit)
            options[unit] = [c for c in range(n_classes) if class_days[c] in unit.feasible.get(c, ())]
            for c in options[unit]:
                pools[c].append(unit)

        def deactivate(unit):
            active.remove(unit)
            for c in options[unit]:
                pools[c].remove(unit)
            options[unit] = []

        assignment = {}
        teams = {c: [] for c in range(n_classes)}

        def size(c):
            return sum(u.size for u in teams[c])

        def has_leader(c):
            return any(u.leader for u in teams[c])

        def free_units(c):
            return [u for u in pools[c] if u not in assignment]

        def alternatives(u):
            return sum(1 for c in options[u] if size(c) + u.size <= self.max_size)

        def place(u, c):
            assignment[u] = c
            teams[c].append(u)

        def remove(u):
            teams[assignment[u]].remove(u)
            del assignment[u]

        def fill(c, candidates):
            """Fill class c from candidates (already sorted by priority) up to max size."""
            for u in candidates:
                if size(c) + u.size <= self.max_size:
                    place(u, c)

        # 1. Open teams most-constrained-first.
        while True:
            best = None
            for c in range(n_classes):
                if teams[c]:
                    continue
                free = free_units(c)
                if sum(u.size for u in free) < self.min_size:
                    continue
                key = (len(free), self.classrooms[c].day_rank(class_days[c]))
                if best is None or key < best[0]:
                    best = (key, c, free)
            if best is None:
                break
            _, c, free = best
            # leader with the fewest alternatives first, then the most constrained others
            free.sort(key=lambda u: (0 if u.leader else 1, alternatives(u), -u.size))
            leaders = [u for u in free if u.leader][:1]
            others = sorted([u for u in free if u not in leaders], key=lambda u: (alternatives(u), -u.size))
            fill(c, leaders + others)
            if size(c) < self.min_size:  # partner sizes did not fit; give the members back
                for u in list(teams[c]):
                    remove(u)
                pools[c] = []

        def improve():
            changed = False
            # 2. Top up open teams with leftover units (prefer teams without a leader for leaders).
            for u in sorted([u for u in active if u not in assignment], key=alternatives):
                open_classes = [c for c in options[u] if teams[c] and size(c) + u.size <= self.max_size]
                if open_classes:
                    open_classes.sort(key=lambda c: (0 if u.leader and not has_leader(c) else 1,
                                                     size(c), self.classrooms[c].day_rank(class_days[c])))
                    place(u, open_classes[0])
                    changed = True

            # 3. One-step chains: move a member out of a full team to make room.
            for u in [u for u in active if u not in assignment]:
                done = False
                for c in options[u]:
                    if not teams[c] or done:
                        continue
                    for v in list(teams[c]):
                        if size(c) - v.size + u.size > self.max_size:
                            continue
                        if v.leader and not u.leader and sum(1 for w in teams[c] if w.leader) == 1:
                            continue  # do not strip the only leader from a team
                        targets = [d for d in options[v] if d != c and teams[d]
                                   and size(d) + v.size <= self.max_size]
                        if targets:
                            remove(v)
                            place(v, targets[0])
                            place(u, c)
                            changed = done = True
                            break

            # 4. Open new teams by borrowing surplus members from oversize teams.
            for c in range(n_classes):
                if teams[c]:
                    continue
                free = free_units(c)
                movable = []
                for u in pools[c]:
                    if u in assignment:
                        d = assignment[u]
                        if size(d) - u.size >= self.min_size and not (u.leader and sum(1 for w in teams[d] if w.leader) == 1):
                            movable.append(u)
                if sum(u.size for u in free) + sum(u.size for u in movable) < self.min_size:
                    continue
                if not free:
                    continue  # only worth opening a team if it places someone new
                for u in movable:
                    remove(u)
                free.sort(key=lambda u: (0 if u.leader else 1, alternatives(u)))
                movable.sort(key=lambda u: (0 if u.leader else 1, alternatives(u)))
                fill(c, free + movable)
                if size(c) < self.min_size:
                    for u in list(teams[c]):
                        remove(u)
                    for u in movable:
                        if u not in assignment:
                            # put the borrowed unit back into an open team with room
                            back = [d for d in options[u] if teams[d] and size(d) + u.size <= self.max_size]
                            if back:
                                place(u, back[0])
                else:
                    changed = True
                for u in movable:  # anything not re-placed goes back to the top-up step
                    if u not in assignment:
                        changed = True
            return changed

        rounds = 0
        while improve() and rounds < 20:
            rounds += 1

        # Partner groups that could not be placed together: place the members individually.
        split = [u for u in active if u.size > 1 and u not in assignment]
        if split:
            for u in split:
                deactivate(u)
                for single in u.singles:
                    activate(single)
            rounds = 0
            while improve() and rounds < 20:
                rounds += 1

        # Dissolve anything under the minimum size so it is reported as unplaced.
        for c in range(n_classes):
            if teams[c] and size(c) < self.min_size:
                for u in list(teams[c]):
                    remove(u)
        return assignment

    def _score(self, assignment: dict, class_days: list) -> tuple:
        placed = sum(u.size for u in assignment)
        teams = {}
        for u, c in assignment.items():
            teams.setdefault(c, []).append(u)
        with_leader = sum(1 for members in teams.values() if any(u.leader for u in members))
        pref_penalty = sum(self.classrooms[c].day_rank(class_days[c]) for c in teams)
        return (placed, with_leader, -pref_penalty, -len(teams))

    # ------------------------------------------------------------- day search

    def _search_days(self):
        groups = self._day_groups()
        n_classes = len(self.classrooms)

        def expand(choice):
            class_days = [None] * n_classes
            for (idxs, _), day in zip(groups, choice):
                for idx in idxs:
                    class_days[idx] = day
            return class_days

        def evaluate(choice, shuffle=False):
            class_days = expand(choice)
            assignment = self._solve(class_days, shuffle=shuffle)
            return self._score(assignment, class_days), assignment

        best_choice, best_score, best_assignment = None, None, None
        for restart in range(self.restarts):
            if restart == 0:
                choice = [days[0] for _, days in groups]
            else:
                choice = [self.rng.choice(days) for _, days in groups]
            score, assignment = evaluate(choice, shuffle=restart > 0)
            improved = True
            while improved:
                improved = False
                order = list(range(len(groups)))
                if restart:
                    self.rng.shuffle(order)
                for g in order:
                    for day in groups[g][1]:
                        if day == choice[g]:
                            continue
                        trial = list(choice)
                        trial[g] = day
                        trial_score, trial_assignment = evaluate(trial)
                        if trial_score > score:
                            choice, score, assignment, improved = trial, trial_score, trial_assignment, True
            if best_score is None or score > best_score:
                best_choice, best_score, best_assignment = choice, score, assignment

        # Re-evaluate deterministically so the reported result is reproducible.
        class_days = expand(best_choice)
        final_assignment = self._solve(class_days)
        if self._score(final_assignment, class_days) < best_score:
            final_assignment = best_assignment
        return class_days, final_assignment

    # ------------------------------------------------------------------ main

    def create_assignments(self):
        for classroom in self.classrooms:
            classroom.unassign_volunteers()

        class_days, assignment = self._search_days()

        for idx, classroom in enumerate(self.classrooms):
            classroom.set_weekday(class_days[idx])
        self.day_choice = {c.teacher.name: c.weekday for c in self.classrooms}

        # leaders first so Classroom.assign_volunteer marks a leader for every team
        for unit, c in sorted(assignment.items(), key=lambda pair: 0 if pair[0].leader else 1):
            for member in unit.members:
                self.classrooms[c].assign_volunteer(member)
            if unit.partner_group:
                unit.partner_group.group_number = self.classrooms[c].group_number

        self.unassigned_partners = []
        for unit in self.units:
            if unit.partner_group and unit not in assignment:
                self.unassigned_partners.append(unit.partner_group)
        self.incomplete_classrooms = [c for c in self.classrooms if len(c.volunteers) < self.min_size]

        return {
            "unassigned": self.unassigned_partners,
            "diagnostics": self.diagnose_unassigned(),
            "summary": self.summary(),
        }

    def summary(self) -> dict:
        placed = sum(1 for v in self.individuals if v.group_number != -1)
        teams = [c for c in self.classrooms if len(c.volunteers) >= self.min_size]
        return {
            "volunteers": len(self.individuals),
            "placed": placed,
            "sort_rate": placed / len(self.individuals) if self.individuals else 0.0,
            "teams_requested": len(self.classrooms),
            "teams_formed": len(teams),
            "teams_without_leader": sum(1 for c in teams if not c.team_leader),
            "travel_before": self.travel_before,
            "travel_after": self.travel_after,
        }

    def diagnose_unassigned(self):
        """Classify every unplaced volunteer:

        - "no_schedule_match": no class works on any of its candidate days (data ceiling).
        - "day_not_chosen": a class works, but only on a day the teacher was not scheduled on.
        - "capacity_or_ordering": a class works on its scheduled day, but there was no room
          or no team could be formed around it.
        """

        unassigned = [v for v in self.individuals if v.group_number == -1]
        per_volunteer = {}
        counts = {"no_schedule_match": 0, "day_not_chosen": 0, "capacity_or_ordering": 0}

        for volunteer in unassigned:
            on_chosen_day, on_other_day = [], []
            for classroom in self.classrooms:
                days = volunteer.availability.can_make_class_any_day(classroom)
                if classroom.weekday in days:
                    on_chosen_day.append(f"{classroom.teacher.name} ({classroom.weekday} "
                                         f"{classroom.start_time.strftime('%I:%M %p')})")
                elif days:
                    on_other_day.append(f"{classroom.teacher.name} ({'/'.join(days)} "
                                        f"{classroom.start_time.strftime('%I:%M %p')})")
            if on_chosen_day:
                category, reasons = "capacity_or_ordering", on_chosen_day
            elif on_other_day:
                category, reasons = "day_not_chosen", on_other_day
            else:
                category = "no_schedule_match"
                slots = volunteer.availability.total_slots()
                reasons = [f"{slots * 15} min of availability marked in total; no class window fits"]
            counts[category] += 1
            per_volunteer[str(volunteer)] = {"category": category, "reasons": reasons}

        counts["per_volunteer"] = per_volunteer
        return counts

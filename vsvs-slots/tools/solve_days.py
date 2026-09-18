"""Pick one visit weekday per teacher for the fall cycle.

Reads data/fall2026_classes.csv (one row per class period, with the teacher's
allowed days in preference order) and data/individuals.csv (the volunteer
application, 15-minute availability grid per weekday). Every class of a
teacher is visited on the same day (teachers ask for this). The chosen days
maximise how many volunteers the whole schedule can actually seat at TEAM
seats per class, using a bipartite matching so volunteers are never counted
twice across concurrent classes. Ties go to the teacher's stated preference.

Usage: python tools/solve_days.py [--team 3] [--out data/fall2026_schedule.csv]
"""

import argparse
import csv
import random
import re
from collections import defaultdict
from pathlib import Path

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday"]
ROOT = Path(__file__).resolve().parent.parent


def mins(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def slot_bounds(label: str) -> tuple[int, int]:
    m = re.match(r".*\[(\d+):(\d+)-(\d+):(\d+)\s*(am|pm)\]", label)
    h1, m1, h2, m2, ap = int(m[1]), int(m[2]), int(m[3]), int(m[4]), m[5]
    if ap == "pm" and h2 != 12:
        h2 += 12
    if ap == "pm" and h1 != 12:
        h1 += 12
    if h1 > h2:  # e.g. [11:45-12:00 pm]
        h1 -= 12
    return h1 * 60 + m1, h2 * 60 + m2


def load_volunteers(path: Path):
    rows = list(csv.DictReader(open(path)))
    slots = [(k, *slot_bounds(k)) for k in rows[0] if k.startswith("Availability [")]
    grid_start = min(s for _, s, _ in slots)
    grid_end = max(e for _, _, e in slots)
    vols = []
    for r in rows:
        free = {d: set() for d in DAYS}
        for k, s, e in slots:
            for d in DAYS:
                if d in r[k]:
                    free[d].add(s)
        vols.append(free)
    return vols, slots, grid_start, grid_end


def free_for(vol, slots, grid, day: str, a: int, b: int) -> bool:
    if a < grid[0] or b > grid[1]:
        return False
    return all(s in vol[day] for _, s, e in slots if s < b and e > a)


def max_matching(edges: dict[int, list[int]], cap: dict[int, int]) -> dict[int, int]:
    """Volunteer -> class, each class at most cap[class] seats."""
    load = defaultdict(int)
    assign: dict[int, int] = {}

    def place(v, seen):
        for c in edges[v]:
            if c in seen:
                continue
            seen.add(c)
            if load[c] < cap[c]:
                assign[v] = c
                load[c] += 1
                return True
            for other, oc in list(assign.items()):
                if oc != c:
                    continue
                load[c] -= 1
                del assign[other]
                if place(other, seen):
                    assign[v] = c
                    load[c] += 1
                    return True
                assign[other] = c
                load[c] += 1
        return False

    for v in edges:
        place(v, set())
    return assign


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--team", type=int, default=3, help="seats per class (2-5)")
    ap.add_argument("--classes", default=ROOT / "data/fall2026_classes.csv")
    ap.add_argument("--volunteers", default=ROOT / "data/individuals.csv")
    ap.add_argument("--out", default=ROOT / "data/fall2026_schedule.csv")
    ap.add_argument("--pin", action="append", default=[], metavar="EMAIL=DAY", help="force a teacher onto a day")
    args = ap.parse_args()
    pins = dict(p.split("=") for p in args.pin)

    classes = list(csv.DictReader(open(args.classes)))
    for i, c in enumerate(classes):
        c["_id"] = i
        c["_a"], c["_b"] = mins(c["start"]), mins(c["end"])
        c["_days"] = [d for d in c["day_options"].split(";") if d in DAYS]
    teachers = defaultdict(list)
    for c in classes:
        if c["email"] in pins:
            c["_days"] = [pins[c["email"]]]
        teachers[c["email"]].append(c)
    vols, slots, gs, ge = load_volunteers(args.volunteers)

    # who could serve each class on each day
    can = {(c["_id"], d): [v for v in range(len(vols)) if free_for(vols[v], slots, (gs, ge), d, c["_a"], c["_b"])]
           for c in classes for d in DAYS}

    def evaluate(choice: dict[str, str]):
        edges = defaultdict(list)
        cap = {}
        for c in classes:
            d = choice[c["email"]]
            cap[c["_id"]] = args.team
            for v in can[(c["_id"], d)]:
                edges[v].append(c["_id"])
        m = max_matching(edges, cap)
        seated = len(m)
        pref_cost = sum(teachers[e][0]["_days"].index(d) for e, d in choice.items())
        return seated, -pref_cost, m

    # start from first preferences, then hill-climb with restarts
    best_choice = {e: cs[0]["_days"][0] for e, cs in teachers.items()}
    best = evaluate(best_choice)
    rng = random.Random(1)
    for restart in range(30):
        choice = dict(best_choice) if restart == 0 else {e: rng.choice(cs[0]["_days"]) for e, cs in teachers.items()}
        score = evaluate(choice)
        improved = True
        while improved:
            improved = False
            for e in teachers:
                for d in teachers[e][0]["_days"]:
                    if d == choice[e]:
                        continue
                    trial = dict(choice)
                    trial[e] = d
                    s = evaluate(trial)
                    if s[:2] > score[:2]:
                        choice, score, improved = trial, s, True
        if score[:2] > best[:2]:
            best_choice, best = choice, score

    seated, _, match = best
    filled = defaultdict(int)
    for v, c in match.items():
        filled[c] += 1

    print(f"team size {args.team}: {seated} of {len(vols)} volunteers seated across {len(classes)} classes "
          f"({len(classes) * args.team} seats)\n")
    by_day = defaultdict(int)
    for c in classes:
        by_day[best_choice[c["email"]]] += 1
    print("classes per day:", dict(by_day), "\n")
    out_rows = []
    for e, cs in teachers.items():
        d = best_choice[e]
        t = cs[0]
        rank = t["_days"].index(d) + 1
        print(f"{t['teacher']:18} {t['school'][:32]:32} -> {d:9} (pref #{rank})")
        for c in cs:
            pool = len(can[(c['_id'], d)])
            flag = "" if filled[c["_id"]] >= min(2, args.team) else "   <-- UNDER-STAFFED"
            print(f"    class {c['class']}: {c['start']}-{c['end']}  seated {filled[c['_id']]}/{args.team}  (pool {pool}){flag}")
            out_rows.append({**{k: v for k, v in c.items() if not k.startswith("_")}, "day": d,
                             "expected_seated": filled[c["_id"]], "pool": pool})
    with open(args.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        w.writeheader()
        w.writerows(out_rows)
    print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()

"""One-off: push the whole visit schedule back to accommodate a calendar
change. Current 4 program weeks (Sep28-Oct1, Oct5-8, Oct12-15, Oct19-22)
become: week 1 shifts +1 week (Oct5-8), weeks 2-4 shift +2 weeks each
(Oct19-22, Oct26-29, Nov2-5) -- skipping what was the Oct12-15 week
entirely. Every ClassSection's day moves by the same delta as its week;
nothing else (signups, capacity, times) is touched.

Dry-run by default. On the Fly machine:

    python -m app.shift_schedule                 # preview
    python -m app.shift_schedule --apply
"""

import argparse
from datetime import date, timedelta

from .database import SessionLocal
from .models import ClassSection

# old ISO (year, week) -> day delta
SHIFT = {
    (2026, 40): timedelta(days=7),   # Sep28-Oct1  -> Oct5-8
    (2026, 41): timedelta(days=14),  # Oct5-8      -> Oct19-22
    (2026, 42): timedelta(days=14),  # Oct12-15    -> Oct26-29
    (2026, 43): timedelta(days=14),  # Oct19-22    -> Nov2-5
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    db = SessionLocal()
    sections = db.query(ClassSection).all()
    unmapped = [s for s in sections if s.day.isocalendar()[:2] not in SHIFT]
    if unmapped:
        print(f"{len(unmapped)} section(s) fall outside the known 4 program weeks — refusing to touch anything:")
        for s in unmapped[:20]:
            print(f"  id={s.id} {s.day} {s.name}")
        return

    by_delta: dict[timedelta, list[ClassSection]] = {}
    for s in sections:
        by_delta.setdefault(SHIFT[s.day.isocalendar()[:2]], []).append(s)
    for delta, secs in sorted(by_delta.items()):
        old_days = sorted({s.day for s in secs})
        new_days = sorted({s.day + delta for s in secs})
        print(f"{len(secs)} section(s): {old_days[0]}..{old_days[-1]} -> {new_days[0]}..{new_days[-1]} (+{delta.days}d)")

    if not args.apply:
        print("\ndry run — nothing written. Re-run with --apply.")
        return

    for s in sections:
        s.day = s.day + SHIFT[s.day.isocalendar()[:2]]
    db.commit()
    print(f"\nshifted {len(sections)} section(s)")


if __name__ == "__main__":
    main()

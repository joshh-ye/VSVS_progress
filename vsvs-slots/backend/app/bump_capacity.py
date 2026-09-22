"""Raise every section's capacity to a new ceiling, in place — this only
ever increases capacity (never shrinks one below its current value or below
its current assigned_count), and touches no Signup rows directly. Existing
rosters, waitlists, and locks are untouched; matching then runs once so any
newly-opened seats get filled from the waitlist.

Dry-run by default. On the Fly machine:

    python -m app.bump_capacity --to 6                 # preview
    python -m app.bump_capacity --to 6 --apply
"""

import argparse

from .database import SessionLocal
from .models import ClassSection
from .services.matching import run_matching


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--to", type=int, required=True, help="new capacity ceiling")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    db = SessionLocal()
    sections = db.query(ClassSection).filter(ClassSection.capacity < args.to).all()
    print(f"{len(sections)} section(s) below capacity {args.to} (of {db.query(ClassSection).count()} total)")
    for s in sections:
        print(f"  {s.school[:28]:28} {s.name[:40]:40} {s.day} capacity {s.capacity} -> {args.to}")

    if not args.apply:
        print("\ndry run — nothing written. Re-run with --apply.")
        return

    for s in sections:
        s.capacity = args.to
    db.commit()
    report = run_matching(db)
    print(f"\nupdated {len(sections)} section(s); matching placed {report['placed_total']}, "
          f"promoted {len(report['promoted'])}, moved {len(report['moved'])}")


if __name__ == "__main__":
    main()

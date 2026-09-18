"""Run the VSVS scheduler.

    python vsvs_scheduler/main.py                       # uses data/*.csv, writes results/
    python vsvs_scheduler/main.py --travel 30           # 30 minutes travel buffer on each side
    python vsvs_scheduler/main.py --interactive         # prompt for file paths like before

Outputs (in --results-dir, default results/):
    assignments.csv   one row per placed volunteer, grouped by team
    unassigned.csv    teams that could not be formed and volunteers left unplaced
    diagnostics.csv   why each unplaced volunteer was not placed
"""

import argparse
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scheduler import Scheduler  # noqa: E402


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Match VSVS volunteers to classroom teams.")
    parser.add_argument("--individuals", default="data/individuals.csv")
    parser.add_argument("--classrooms", default="data/classrooms.csv")
    parser.add_argument("--partners", default="data/partners.csv",
                        help="partner requests csv, or 'skip'")
    parser.add_argument("--results-dir", default="results")
    parser.add_argument("--travel", type=int, default=None,
                        help="minutes a volunteer must be free before AND after class (sets both)")
    parser.add_argument("--travel-before", type=int, default=15)
    parser.add_argument("--travel-after", type=int, default=15)
    parser.add_argument("--min-size", type=int, default=3)
    parser.add_argument("--max-size", type=int, default=5)
    parser.add_argument("--per-class-days", action="store_true",
                        help="let each class period pick its own weekday instead of one day per teacher")
    parser.add_argument("--restarts", type=int, default=6, help="starting points for the day search")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--interactive", action="store_true", help="prompt for the input files")
    args = parser.parse_args(argv)
    if args.travel is not None:
        args.travel_before = args.travel_after = args.travel
    if args.partners and not os.path.isfile(args.partners):
        args.partners = "skip"
    return args


def build_scheduler(args):
    if args.interactive:
        paths = dict(individuals_path=None, classrooms_path=None, partners_path=None)
    else:
        paths = dict(individuals_path=args.individuals, classrooms_path=args.classrooms,
                     partners_path=args.partners)
    return Scheduler(travel_before=args.travel_before, travel_after=args.travel_after,
                     max_team_size=args.max_size, min_team_size=args.min_size,
                     same_day_per_teacher=not args.per_class_days,
                     restarts=args.restarts, seed=args.seed, **paths)


def write_results(vsvs_scheduler, results, results_dir):
    os.makedirs(results_dir, exist_ok=True)
    min_size = vsvs_scheduler.min_size

    with open(os.path.join(results_dir, 'diagnostics.csv'), 'w', newline='') as diagnostics_csv:
        csv_writer = csv.writer(diagnostics_csv, delimiter=',')
        csv_writer.writerow(['Volunteer', 'Category', 'Details'])
        for volunteer, info in results["diagnostics"]['per_volunteer'].items():
            csv_writer.writerow([volunteer, info['category'], ' | '.join(info['reasons'])])

    with open(os.path.join(results_dir, 'assignments.csv'), 'w', newline='') as assignments_csv:
        csv_writer = csv.writer(assignments_csv, delimiter=',')
        csv_writer.writerow(
            ['Group Number', 'First Name', 'Last Name', 'Email', 'Phone Number', 'Team Leader', 'Board Member',
             'Teacher', 'School', 'Day', 'Start Time', 'End Time']
        )
        group_num = 1
        for classroom in vsvs_scheduler.classrooms:
            if len(classroom.volunteers) >= min_size:
                for volunteer in classroom.volunteers:
                    csv_writer.writerow([
                        group_num, volunteer.first, volunteer.last, volunteer.email, volunteer.phone,
                        'True' if volunteer.assigned_leader else '',
                        'True' if volunteer.board else '',
                        classroom.teacher.name, classroom.teacher.school, classroom.weekday,
                        classroom.start_time.strftime('%I:%M %p'), classroom.end_time.strftime('%I:%M %p'),
                    ])
                group_num += 1

    with open(os.path.join(results_dir, 'unassigned.csv'), 'w', newline='') as unassigned_csv:
        csv_writer = csv.writer(unassigned_csv, delimiter=',')
        csv_writer.writerow(['Type', 'Name / Teacher', 'Email', 'Phone', 'Team Leader', 'Board Member',
                             'Day(s)', 'Start', 'End', 'Reason'])
        for classroom in vsvs_scheduler.classrooms:
            if len(classroom.volunteers) < min_size:
                csv_writer.writerow([
                    'Team not formed', classroom.teacher.name, classroom.teacher.email, classroom.teacher.phone,
                    '', '', '/'.join(classroom.candidate_days()),
                    classroom.start_time.strftime('%I:%M %p'), classroom.end_time.strftime('%I:%M %p'),
                    f'{len(classroom.volunteers)} volunteer(s) could be placed',
                ])
        diagnostics = results["diagnostics"]['per_volunteer']
        for volunteer in vsvs_scheduler.individuals:
            if volunteer.group_number == -1:
                info = diagnostics.get(str(volunteer), {})
                csv_writer.writerow([
                    'Volunteer', f'{volunteer.first} {volunteer.last}', volunteer.email, volunteer.phone,
                    'True' if volunteer.leader_app else '', 'True' if volunteer.board else '',
                    ' | '.join(f"{day[:3]}: " + ', '.join(t.strftime('%I:%M') for t in getattr(volunteer.availability, day))
                               for day in ('Monday', 'Tuesday', 'Wednesday', 'Thursday')
                               if getattr(volunteer.availability, day)),
                    '', '', info.get('category', ''),
                ])


def print_report(vsvs_scheduler, results):
    summary = results["summary"]
    diagnostics = results["diagnostics"]
    print("\n==== Teams ====")
    for classroom in vsvs_scheduler.classrooms:
        status = "OK " if len(classroom.volunteers) >= vsvs_scheduler.min_size else "-- "
        leader = "" if classroom.team_leader or not classroom.volunteers else "  (no team leader)"
        print(f"{status}{classroom}: {len(classroom.volunteers)} volunteers{leader}")

    if results["unassigned"]:
        print("\nPartner groups that could not be placed together:")
        for group in results["unassigned"]:
            print("  ", group)

    print("\n==== Summary ====")
    print(f"Travel buffer: {summary['travel_before']} min before / {summary['travel_after']} min after class")
    print(f"Teams formed: {summary['teams_formed']} of {summary['teams_requested']} requested "
          f"({summary['teams_without_leader']} without a team leader)")
    print(f"Volunteers placed: {summary['placed']} of {summary['volunteers']} "
          f"= {summary['sort_rate']:.0%} sort rate")
    print(f"Unplaced volunteers: {summary['volunteers'] - summary['placed']}")
    print(f"  - no class works on any of the teacher's days: {diagnostics['no_schedule_match']}")
    print(f"  - a class works, but only on a day that teacher was not scheduled: {diagnostics['day_not_chosen']}")
    print(f"  - a class works on its scheduled day, but no room / no team: {diagnostics['capacity_or_ordering']}")


def main(argv=None):
    args = parse_args(argv)
    vsvs_scheduler = build_scheduler(args)
    results = vsvs_scheduler.create_assignments()
    write_results(vsvs_scheduler, results, args.results_dir)
    print_report(vsvs_scheduler, results)
    print(f"\nResults written to {args.results_dir}/")
    return results


if __name__ == '__main__':
    main()

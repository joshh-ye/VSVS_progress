import csv

from scheduler import Scheduler


def main():

    vsvs_scheduler = Scheduler()
    results = vsvs_scheduler.create_assignments()
    print(results["unassigned"])

    diagnostics = results["diagnostics"]
    print(f"\nUnassigned volunteers: {len(diagnostics['per_volunteer'])}")
    print(f"  - no schedule match with any classroom: {diagnostics['no_schedule_match']}")
    print(f"  - schedule worked somewhere but not placed (capacity/ordering): {diagnostics['capacity_or_ordering']}")

    with open('results/diagnostics.csv', 'w', newline='') as diagnostics_csv:
        csv_writer = csv.writer(diagnostics_csv, delimiter=',')
        csv_writer.writerow(['Volunteer', 'Category', 'Reasons'])
        for volunteer, info in diagnostics['per_volunteer'].items():
            csv_writer.writerow([volunteer, info['category'], ' | '.join(info['reasons'])])

    with open('results/assignments.csv', 'w', newline='') as assignments_csv:
        csv_writer = csv.writer(assignments_csv, delimiter=',')
        csv_writer.writerow(
            ['Group Number', 'First Name', 'Last Name', 'Email', 'Phone Number', 'Team Leader', 'Board Member',
             'Teacher', 'Day', 'Start Time', 'End Time']
        )

        group_num = 1
        for classroom in vsvs_scheduler.classrooms:
            if len(classroom.volunteers) >= 3:
                for volunteer in classroom.volunteers:
                    csv_writer.writerow(
                        [
                            group_num,
                            volunteer.first,
                            volunteer.last,
                            volunteer.email,
                            volunteer.phone,
                            (lambda x: 'True' if x else '')(volunteer.assigned_leader),
                            (lambda x: 'True' if x else '')(volunteer.board),
                            classroom.teacher.name,
                            classroom.weekday,
                            classroom.start_time.strftime('%I:%M %p'),
                            classroom.end_time.strftime('%I:%M %p')
                        ]
                    )
                group_num += 1

    with open('results/unassigned.csv', 'w', newline='') as unassigned_csv:
        csv_writer = csv.writer(unassigned_csv, delimiter=',')
        csv_writer.writerow(
            [ 'Group', 'First Name', 'Last Name', 'Email', 'Phone Number', 'Team Leader', 'Board Member', 'Teacher',
             'Availability', 'Start', 'End', 'Day']
        )
        for classroom in vsvs_scheduler.classrooms:
            if len(classroom.volunteers) < 3:
                csv_writer.writerow(
                    [
                        '',
                        '',
                        classroom.teacher.name,
                        classroom.teacher.email,
                        classroom.teacher.phone,
                        '',
                        '',
                        'True',
                        '',
                        classroom.start_time.strftime('%I:%M %p'),
                        classroom.end_time.strftime('%I:%M %p'),
                        classroom.weekday
                    ]
                )
        csv_writer.writerow(['']*6)

        for volunteer in vsvs_scheduler.individuals:
            if volunteer.group_number == -1:
                csv_writer.writerow(
                    [
                        0,
                        volunteer.first,
                        volunteer.last,
                        volunteer.email,
                        volunteer.phone,
                        (lambda x: 'True' if x else '')(volunteer.assigned_leader),
                        (lambda x: 'True' if x else '')(volunteer.board),
                        '',
                        [x.strftime('%I:%M %p') for x in volunteer.availability.Monday],
                        [x.strftime('%I:%M %p') for x in volunteer.availability.Tuesday],
                        [x.strftime('%I:%M %p') for x in volunteer.availability.Wednesday],
                        [x.strftime('%I:%M %p') for x in volunteer.availability.Thursday]
                    ]
                )


# runs main
if __name__ == '__main__':
    main()

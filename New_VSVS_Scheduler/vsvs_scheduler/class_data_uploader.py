from applicants.classroom import Classroom
from applicants.teacher import Teacher
from abstract_data_uploader import AbstractDataUploader


class ClassDataUploader(AbstractDataUploader):
    def __init__(self, filename: str = None):
        """Uploads class data from classrooms.csv into Classroom objects (one per class period)."""

        super().__init__("classrooms", filename)
        self.group_num = 0
        self.import_data()

    def process_row_data(self, row: dict):
        number_of_classes = int(row['Number of Classes'])
        teacher = Teacher(
            name=row['Name'].strip(),
            phone=row['Cell Phone Number'],
            school=row['School'],
            email=row['Email Address']
        )

        # Every class period a teacher lists is its own VSVS team.
        for i in range(number_of_classes):
            class_num = i + 1
            tag = f'Class {class_num} of {number_of_classes}'
            start_time = row.get(f'Start Time ({tag})', '')
            end_time = row.get(f'End Time ({tag})', '')

            if not start_time or not end_time:
                print(f"  WARNING: skipping {teacher.name} {tag} - missing start/end time")
                continue

            classroom = Classroom(
                group_number=self.group_num + 1,
                teacher=teacher,
                start_time=start_time,
                end_time=end_time,
                weekdays=[row.get(f'Days ({tag}) [{pref} Preference]', '')
                          for pref in ('1st', '2nd', '3rd', '4th')]
            )

            if classroom.start_time >= classroom.end_time:
                print(f"  WARNING: skipping {teacher.name} {tag} "
                      f"- invalid start/end time ({start_time} >= {end_time})")
                continue
            if not classroom.candidate_days():
                print(f"  WARNING: skipping {teacher.name} {tag} - no valid weekday preference")
                continue

            self.group_num += 1
            self.applicants.append(classroom)

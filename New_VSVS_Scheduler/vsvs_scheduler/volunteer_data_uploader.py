from abstract_data_uploader import AbstractDataUploader
from applicants.schedule import Schedule
from applicants.volunteer import Volunteer


class VolunteerDataUploader(AbstractDataUploader):
    # individuals.csv layout: 15 identity columns followed by 40 availability slots
    AVAILABILITY_START = 15
    AVAILABILITY_SLOTS = 40

    def __init__(self, filename: str = None):
        """Uploads volunteer data from individuals.csv into Volunteer objects."""

        super().__init__("individuals", filename)
        self.import_data()

    def process_row_data(self, row: dict):
        values = list(row.values())
        raw_schedule = values[self.AVAILABILITY_START:self.AVAILABILITY_START + self.AVAILABILITY_SLOTS]

        volunteer = Volunteer(
            first=row['First Name'].strip().lower().capitalize(),
            last=row['Last Name'].strip().lower().capitalize(),
            phone=row['Phone'],
            email=row['Email Address'].strip(),
            leader_app=row['Team Leader'].strip().lower() == 'yes',
            schedule=Schedule(raw_schedule),
            board_member=row['Board Member'].strip().lower() == 'yes'
        )

        self.applicants.append(volunteer)

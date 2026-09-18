from abstract_data_uploader import AbstractDataUploader
from applicants.partners import Partners


class PartnerDataUploader(AbstractDataUploader):
    def __init__(self, individual_volunteers: list, filename: str = None):
        """Uploads partner requests from partners.csv into Partners objects.

        Two people who each list the other end up in one group; a person who
        appears in several requests is kept in the largest group that can be
        resolved against the volunteer list.
        """

        super().__init__("partners", filename)
        self.individuals = individual_volunteers
        self.by_email = {v.email.lower(): v for v in individual_volunteers}
        self.partners_not_found = []
        self.requests = []
        self.import_data()
        self.build_groups()

    def process_row_data(self, row: dict):
        number_of_partners = int(float(row['Number of Partners'] or 0))
        emails = [row['Email Address'].strip().lower()]
        for i in range(2, max(number_of_partners, 2) + 1):
            email = (row.get(f'Group Member #{i}') or '').strip().lower()
            if email:
                emails.append(email)

        members = []
        for email in emails:
            if email in self.by_email and self.by_email[email] not in members:
                members.append(self.by_email[email])
        missing = [e for e in emails if e not in self.by_email]
        if missing:
            self.partners_not_found.append((emails[0], missing))
        if len(members) > 1:
            self.requests.append(members)

    def report_import(self):
        pass  # reported by build_groups once the groups are resolved

    def build_groups(self):
        if self.filename is None:
            return
        claimed = set()
        # Largest requests first so a 3-person request wins over a 2-person subset.
        for members in sorted(self.requests, key=len, reverse=True):
            members = [m for m in members if m not in claimed]
            if len(members) > 1:
                self.applicants.append(Partners(members))
                claimed.update(members)
        print(f"Partner groups formed: {len(self.applicants)} "
              f"({len(self.partners_not_found)} requests named someone not in the volunteer list)")

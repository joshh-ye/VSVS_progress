from abc import ABC, abstractmethod
import csv
import os


class AbstractDataUploader(ABC):
    def __init__(self, applicant_type: str, filename: str = None):
        """Abstract class for uploading data from a csv file into objects.

        filename: path to the csv. If omitted the user is prompted; if it is the
        string "skip" the import is skipped.
        """

        super().__init__()
        self.applicant_type = applicant_type
        self.filename = self.resolve_filename(filename)
        self.applicants = []

    def resolve_filename(self, filename):
        if filename is None:
            return self.file_prompt(self.applicant_type)
        if str(filename).strip().lower() in ("skip", "s", ""):
            print(f"\nSkipping {self.applicant_type} import.")
            return None
        if not os.path.isfile(filename):
            raise FileNotFoundError(f"{self.applicant_type} file not found: {filename}")
        print(f"\nImporting {self.applicant_type} from {filename} ...")
        return filename

    def file_prompt(self, applicant_file: str) -> str:
        """Prompt user for file path to csv file."""

        filename = input(f"Enter the file path to the {applicant_file} file (or 'skip' to skip):\n")

        while not os.path.isfile(filename):
            if filename.strip().lower() in ("skip", "s"):
                print(f"\nSkipping {applicant_file} import.")
                return None
            if filename == "" or filename is None:
                filename = f"data/{applicant_file}.csv"
            else:
                filename = input(f"Enter the file path to the {applicant_file} file (or 'skip' to skip):\n")

        print(f"\nImporting {applicant_file} ...")
        return filename

    def import_data(self):
        """Import data from csv file into objects."""

        if self.filename is None:
            return

        with open(self.filename, newline="") as current_csv:
            for row in csv.DictReader(current_csv):
                self.process_row_data(row)

        self.report_import()

    def report_import(self):
        print(f"Import complete. {len(self.applicants)} records added.")

    @abstractmethod
    def process_row_data(self, row: dict):
        """Process one csv row into an object."""
        pass

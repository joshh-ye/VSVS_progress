"""
Converts the "VSVS Volunteer Application" Excel export (Microsoft Forms) into
the individuals.csv (and partners.csv) files expected by the VSVS Scheduler.

Usage:
    python convert_s26.py [input.xlsx] [output.csv] [--from YYYY-MM-DD] [--to YYYY-MM-DD]

Defaults:
    input:     data/VSVS Volunteer Application.xlsx
    output:    data/individuals.csv  (partners are written next to it as partners.csv)
    window:    2026-08-01 .. 2026-09-30  (the current application cycle)

Policy:
  * Only applicants whose submission "Start time" falls inside the date window
    are kept. The export accumulates every cycle in one sheet, so this is how
    a cycle is selected (the old hard-coded row offset was fragile).
  * Only "VSVS Local Classroom program" applicants are kept -- the other
    programs have no classroom data in this scheduler.
  * Duplicate submissions (same email) keep the most recent one.
  * Applicants who asked to be placed with partners are also written to
    partners.csv so the scheduler keeps them on the same team.
"""

import sys
import csv
import os
from datetime import datetime
import openpyxl


# Expected output CSV column headers (must match what VolunteerDataUploader reads)
OUTPUT_HEADERS = [
    "Email Address",
    "FAQ Acknowledgement",
    "Dress Code Acknowledgment",
    "First Name",
    "Last Name",
    "VUnet ID",
    "Phone",
    "School",
    "Year",
    "Major",
    "Special needs",
    "T-shirt size",
    "Board Member",
    "Team Leader",
    "Previous Experience (Leader)",
    # 40 time-slot columns (7:15am - 5:15pm in 15-min blocks)
    "Availability [7:15-7:30 am]",
    "Availability [7:30-7:45 am]",
    "Availability [7:45-8:00 am]",
    "Availability [8:00-8:15 am]",
    "Availability [8:15-8:30 am]",
    "Availability [8:30-8:45 am]",
    "Availability [8:45-9:00 am]",
    "Availability [9:00-9:15 am]",
    "Availability [9:15-9:30 am]",
    "Availability [9:30-9:45 am]",
    "Availability [9:45-10:00 am]",
    "Availability [10:00-10:15 am]",
    "Availability [10:15-10:30 am]",
    "Availability [10:30-10:45 am]",
    "Availability [10:45-11:00 am]",
    "Availability [11:00-11:15 am]",
    "Availability [11:15-11:30 am]",
    "Availability [11:30-11:45 am]",
    "Availability [11:45-12:00 pm]",
    "Availability [12:00-12:15 pm]",
    "Availability [12:15-12:30 pm]",
    "Availability [12:30-12:45 pm]",
    "Availability [12:45-1:00 pm]",
    "Availability [1:00-1:15 pm]",
    "Availability [1:15-1:30 pm]",
    "Availability [1:30-1:45 pm]",
    "Availability [1:45-2:00 pm]",
    "Availability [2:00-2:15 pm]",
    "Availability [2:15-2:30 pm]",
    "Availability [2:30-2:45 pm]",
    "Availability [2:45-3:00 pm]",
    "Availability [3:00-3:15 pm]",
    "Availability [3:15-3:30 pm]",
    "Availability [3:30-3:45 pm]",
    "Commitments [3:45-4:00 pm]",
    "Commitments [4:00-4:15 pm]",
    "Commitments [4:15-4:30 pm]",
    "Commitments [4:30-4:45 pm]",
    "Commitments [4:45-5:00pm]",
    "Commitments [5:00-5:15pm]",
]

PARTNER_HEADERS = ["Timestamp", "Email Address", "Number of Partners",
                   "Group Member #2", "Group Member #3", "Group Member #4", "Group Member #5"]

# Excel column indices (0-based) in the Microsoft Forms export
S26_START_TIME = 1
S26_EMAIL = 3
S26_FIRST_NAME = 5
S26_LAST_NAME = 6
S26_VUNET_ID = 8
S26_PHONE = 9
S26_TSHIRT = 10
S26_SCHOOL = 11
S26_YEAR = 12
S26_MAJOR = 13
S26_BOARD_MEMBER = 16
S26_DRESS_CODE = 18
S26_PROGRAM = 19
S26_TEAM_LEADER = 57
S26_PREV_LEADER = 58
S26_PARTNER_REQUEST = 61
S26_NUM_PARTNERS = 90
S26_PARTNER_EMAILS = [91, 92, 93, 94]

DEFAULT_INPUT = "data/VSVS Volunteer Application.xlsx"
DEFAULT_OUTPUT = "data/individuals.csv"
DEFAULT_WINDOW_START = "2026-08-01"
DEFAULT_WINDOW_END = "2026-09-30"

# Only these program selections map to the Local Classroom scheduler; other
# programs (Hospital, Community Outreach, HHPH, STEM Speaks, Rural Outreach)
# have no classroom data here and must be scheduled separately.
LOCAL_CLASSROOM_PROGRAM = "VSVS Local Classroom program"

# S26 availability: cols 21-55 cover 7:00am-3:45pm in 15-min blocks
# Program expects 7:15am-5:15pm, so we skip col 21 (7:00-7:15) and start at col 22
S26_AVAIL_START = 22  # 7:15-7:30am (maps to output slot index 0)
S26_AVAIL_END = 56    # exclusive; col 55 = 3:30-3:45pm (maps to output slot index 33)


def clean(value, default=""):
    if value is None:
        return default
    text = str(value).strip()
    if text in ("None", ""):
        return default
    return text


def convert_availability(cell_value):
    """Convert S26 availability cell to the expected CSV format.

    S26 format:  "Monday;Wednesday" or "None" or None
    Expected:    "Monday, Wednesday" or ""
    """
    raw = clean(cell_value)
    if not raw:
        return ""
    if raw.startswith("'") and raw.endswith("'"):
        raw = raw[1:-1]
    days = [d.strip() for d in raw.split(";") if d.strip() and d.strip() != "None"]
    return ", ".join(days)


def convert_row(row):
    """Convert a single S26 Excel row (tuple of cell values) to a CSV row dict."""
    out = {}
    out["Email Address"] = clean(row[S26_EMAIL]).lower()
    out["FAQ Acknowledgement"] = ""
    out["Dress Code Acknowledgment"] = clean(row[S26_DRESS_CODE])
    out["First Name"] = clean(row[S26_FIRST_NAME])
    out["Last Name"] = clean(row[S26_LAST_NAME])
    out["VUnet ID"] = clean(row[S26_VUNET_ID])
    out["Phone"] = clean(row[S26_PHONE])
    out["School"] = clean(row[S26_SCHOOL])
    out["Year"] = clean(row[S26_YEAR])
    out["Major"] = clean(row[S26_MAJOR])
    out["Special needs"] = ""
    out["T-shirt size"] = clean(row[S26_TSHIRT])
    out["Board Member"] = clean(row[S26_BOARD_MEMBER], "No")
    out["Team Leader"] = clean(row[S26_TEAM_LEADER], "No")
    out["Previous Experience (Leader)"] = clean(row[S26_PREV_LEADER], "No")

    # Availability: S26 cols 22-55 -> output slots 0-33 (7:15am - 3:45pm)
    avail_slots = [convert_availability(row[col_idx]) for col_idx in range(S26_AVAIL_START, S26_AVAIL_END)]

    # Pad remaining 6 slots (3:45pm - 5:15pm) with empty strings
    while len(avail_slots) < 40:
        avail_slots.append("")

    avail_headers = OUTPUT_HEADERS[15:]  # the 40 time-slot headers
    for header, value in zip(avail_headers, avail_slots):
        out[header] = value

    return out


def partner_row(row):
    """Return a partners.csv row for this applicant, or None if they didn't request partners."""
    if clean(row[S26_PARTNER_REQUEST]).lower() != "yes":
        return None
    emails = [clean(row[c]).lower() for c in S26_PARTNER_EMAILS]
    emails = [e for e in emails if e]
    if not emails:
        return None
    try:
        number = int(float(clean(row[S26_NUM_PARTNERS], "0")))
    except ValueError:
        number = 0
    number = max(number, len(emails) + 1)
    out = {
        "Timestamp": row[S26_START_TIME].strftime("%m/%d/%y %H:%M") if row[S26_START_TIME] else "",
        "Email Address": clean(row[S26_EMAIL]).lower(),
        "Number of Partners": str(number),
    }
    for i, header in enumerate(PARTNER_HEADERS[3:]):
        out[header] = emails[i] if i < len(emails) else ""
    return out


def parse_args(argv):
    positional = []
    window_start, window_end = DEFAULT_WINDOW_START, DEFAULT_WINDOW_END
    i = 0
    while i < len(argv):
        if argv[i] == "--from":
            window_start = argv[i + 1]
            i += 2
        elif argv[i] == "--to":
            window_end = argv[i + 1]
            i += 2
        else:
            positional.append(argv[i])
            i += 1
    input_path = positional[0] if len(positional) > 0 else DEFAULT_INPUT
    output_path = positional[1] if len(positional) > 1 else DEFAULT_OUTPUT
    return (input_path, output_path,
            datetime.strptime(window_start, "%Y-%m-%d"),
            datetime.strptime(window_end, "%Y-%m-%d").replace(hour=23, minute=59, second=59))


def main():
    input_path, output_path, window_start, window_end = parse_args(sys.argv[1:])
    partners_path = os.path.join(os.path.dirname(output_path) or ".", "partners.csv")

    print(f"Reading volunteer data from: {input_path}")
    print(f"Keeping submissions between {window_start.date()} and {window_end.date()}")
    wb = openpyxl.load_workbook(input_path, read_only=True)
    ws = wb.active

    rows = list(ws.iter_rows(min_row=2, values_only=True))
    print(f"Found {len(rows)} rows in the export")

    by_email = {}
    partners = {}
    skipped_window = skipped_program = skipped_blank = duplicates = 0
    for row in rows:
        submitted = row[S26_START_TIME]
        if submitted is None or not (window_start <= submitted <= window_end):
            skipped_window += 1
            continue
        email = clean(row[S26_EMAIL]).lower()
        if not email:
            skipped_blank += 1
            continue
        if not clean(row[S26_PROGRAM]).startswith(LOCAL_CLASSROOM_PROGRAM):
            skipped_program += 1
            continue
        if email in by_email:
            duplicates += 1
            if submitted <= by_email[email][0]:
                continue  # keep the newer submission
        by_email[email] = (submitted, convert_row(row))
        p = partner_row(row)
        if p:
            partners[email] = p
        else:
            partners.pop(email, None)

    # Oldest submission first, matching the order of the original export
    converted = [entry for _, entry in sorted(by_email.values(), key=lambda pair: pair[0])]

    print(f"Converted {len(converted)} volunteers "
          f"({skipped_window} outside the date window, {skipped_program} other programs, "
          f"{skipped_blank} blank, {duplicates} duplicate submissions collapsed)")

    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_HEADERS)
        writer.writeheader()
        writer.writerows(converted)
    print(f"Wrote output to: {output_path}")

    with open(partners_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=PARTNER_HEADERS)
        writer.writeheader()
        writer.writerows(partners.values())
    print(f"Wrote {len(partners)} partner requests to: {partners_path}")
    wb.close()


if __name__ == "__main__":
    main()

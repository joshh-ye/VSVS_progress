"""
Converts S26 Volunteer App Data Excel file to the individuals.csv format
expected by the VSVS Scheduler.

Usage:
    python convert_s26.py [input.xlsx] [output.csv]

Defaults:
    input:  S26 Volunteer App Data.xlsx
    output: data/individuals.csv
"""

import sys
import csv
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

# S26 Excel column indices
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
S26_TEAM_LEADER = 57
S26_PREV_LEADER = 58

# S26 availability: cols 21-55 cover 7:00am-3:45pm in 15-min blocks
# Program expects 7:15am-5:15pm, so we skip col 21 (7:00-7:15) and start at col 22
S26_AVAIL_START = 22  # 7:15-7:30am (maps to output slot index 0)
S26_AVAIL_END = 56    # exclusive; col 55 = 3:30-3:45pm (maps to output slot index 33)


def convert_availability(cell_value):
    """Convert S26 availability cell to the expected CSV format.

    S26 format:  "Monday;Wednesday" or "None" or None
    Expected:    "Monday, Wednesday" or ""
    """
    if cell_value is None or str(cell_value).strip() in ("None", ""):
        return ""
    raw = str(cell_value).strip()
    # Strip surrounding quotes if present (openpyxl sometimes preserves them)
    if raw.startswith("'") and raw.endswith("'"):
        raw = raw[1:-1]
    if raw == "None":
        return ""
    # Replace semicolons with ", ", filtering out "None" entries
    days = [d.strip() for d in raw.split(";") if d.strip() and d.strip() != "None"]
    return ", ".join(days)


def convert_row(row):
    """Convert a single S26 Excel row (tuple of cell values) to a CSV row dict."""
    out = {}
    out["Email Address"] = str(row[S26_EMAIL] or "").strip()
    out["FAQ Acknowledgement"] = ""
    out["Dress Code Acknowledgment"] = str(row[S26_DRESS_CODE] or "").strip()
    out["First Name"] = str(row[S26_FIRST_NAME] or "").strip()
    out["Last Name"] = str(row[S26_LAST_NAME] or "").strip()
    out["VUnet ID"] = str(row[S26_VUNET_ID] or "").strip()
    out["Phone"] = str(row[S26_PHONE] or "").strip()
    out["School"] = str(row[S26_SCHOOL] or "").strip()
    out["Year"] = str(row[S26_YEAR] or "").strip()
    out["Major"] = str(row[S26_MAJOR] or "").strip()
    out["Special needs"] = ""
    out["T-shirt size"] = str(row[S26_TSHIRT] or "").strip()
    out["Board Member"] = str(row[S26_BOARD_MEMBER] or "No").strip()
    out["Team Leader"] = str(row[S26_TEAM_LEADER] or "No").strip()
    out["Previous Experience (Leader)"] = str(row[S26_PREV_LEADER] or "No").strip()

    # Availability: S26 cols 22-55 → output slots 0-33 (7:15am - 3:45pm)
    avail_slots = []
    for col_idx in range(S26_AVAIL_START, S26_AVAIL_END):
        avail_slots.append(convert_availability(row[col_idx]))

    # Pad remaining 6 slots (3:45pm - 5:15pm) with empty strings
    while len(avail_slots) < 40:
        avail_slots.append("")

    # Write availability into output dict
    avail_headers = OUTPUT_HEADERS[15:]  # the 40 time-slot headers
    for header, value in zip(avail_headers, avail_slots):
        out[header] = value

    return out


def main():
    input_path = sys.argv[1] if len(sys.argv) > 1 else "S26 Volunteer App Data.xlsx"
    output_path = sys.argv[2] if len(sys.argv) > 2 else "data/individuals.csv"

    print(f"Reading S26 data from: {input_path}")
    wb = openpyxl.load_workbook(input_path, read_only=True)
    ws = wb.active

    rows = list(ws.iter_rows(min_row=2, values_only=True))  # skip header
    print(f"Found {len(rows)} volunteer records")

    converted = []
    skipped = 0
    for row in rows:
        # Skip rows with no email (empty/invalid)
        email = row[S26_EMAIL]
        if not email or str(email).strip() == "":
            skipped += 1
            continue
        converted.append(convert_row(row))

    print(f"Converted {len(converted)} volunteers ({skipped} skipped)")

    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_HEADERS)
        writer.writeheader()
        writer.writerows(converted)

    print(f"Wrote output to: {output_path}")
    wb.close()


if __name__ == "__main__":
    main()

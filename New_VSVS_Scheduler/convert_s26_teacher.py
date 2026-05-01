"""
Converts S26 Teacher App Data Excel file to the tea_PADDED.csv format
expected by the VSVS Scheduler (ClassDataUploader).

Usage:
    python convert_s26_teacher.py [input.xlsx] [output.csv]

Defaults:
    input:  S26 Teacher App Data.xlsx
    output: data/tea_PADDED.csv
"""

import sys
import csv
import re
import openpyxl


# --- S26 Excel column indices ---
S26_TITLE = 43
S26_TEACHER_NAME = 44
S26_TEACHER_EMAIL = 45
S26_TEACHER_PHONE = 46
S26_SCHOOL_PHONE = 47
S26_SCHOOL_EXT = 48
S26_DAY_PREF = 52
S26_GRADE = 53
S26_NUM_CLASSES = 55

# Schools can come from one of several columns depending on type
S26_SCHOOL_MNPS = 6
S26_SCHOOL_NON_DAVIDSON = 7
S26_SCHOOL_DAVIDSON_PRIV = 8
S26_SCHOOL_CUSTOM = 9

# Per-class columns: (start_time, end_time, num_students)
S26_CLASS_COLS = [
    (56, 57, 58),   # Class 1
    (61, 62, 63),   # Class 2
    (66, 67, 68),   # Class 3
    (71, 72, 73),   # Class 4
    (76, 77, 78),   # Class 5
    (81, 82, 83),   # Class 6
]


def build_output_headers():
    """Build the 179-column header list matching tea_PADDED.csv format."""
    headers = [
        "Timestamp", "Email Address", "Preferred Title", "Name",
        "Cell Phone Number", "Alternate Contact", "School",
        "School Phone Number", "School Extension Number", "Number of Classes",
    ]
    # For each total (1-6), for each class in that total, add 8 columns
    for total in range(1, 7):
        for class_num in range(1, total + 1):
            tag = f"Class {class_num} of {total}"
            headers.append(f"Grade ({tag})")
            headers.append(f"Days ({tag}) [1st Preference]")
            headers.append(f"Days ({tag}) [2nd Preference]")
            headers.append(f"Days ({tag}) [3rd Preference]")
            headers.append(f"Days ({tag}) [4th Preference]")
            headers.append(f"Start Time ({tag})")
            headers.append(f"End Time ({tag})")
            # Note: tea_PADDED has an extra space in "Number of Students  (Class 1 of 3)"
            if tag == "Class 1 of 3":
                headers.append(f"Number of Students  ({tag})")
            else:
                headers.append(f"Number of Students ({tag})")
    headers.append("Are there any important things we need to know about your classes or your school?")
    return headers


OUTPUT_HEADERS = build_output_headers()


def normalize_time(raw_time):
    """Parse various S26 time formats into 'HH:MM:SS AM/PM' format.

    Handles: '8:55 AM', '8:15', '1:00 pm', '09:40', '8:55am',
             and freetext like 'M,Tu,F 8:55, TH 9:40' (extracts first time).

    Returns normalized string or None if unparseable.
    """
    if raw_time is None:
        return None

    raw = str(raw_time).strip()
    if not raw:
        return None

    # Try to extract the first time pattern from the string
    # Match patterns like: 8:55 AM, 8:55am, 08:55, 8:55
    match = re.search(r'(\d{1,2}):(\d{2})\s*(am|pm|AM|PM)?', raw)
    if not match:
        print(f"  WARNING: Could not parse time: {repr(raw)}")
        return None

    hour = int(match.group(1))
    minute = int(match.group(2))
    ampm = match.group(3)

    if ampm:
        ampm = ampm.upper()
    else:
        # Infer AM/PM from hour (school hours: 7-11 = AM, 12 = PM, 1-6 = PM)
        if 7 <= hour <= 11:
            ampm = "AM"
        elif hour == 12:
            ampm = "PM"
        elif 1 <= hour <= 6:
            ampm = "PM"
        else:
            ampm = "AM"

    # Format as HH:MM:SS AM/PM
    return f"{hour:02d}:{minute:02d}:00 {ampm}"


def get_school(row):
    """Extract school name from whichever S26 column has it."""
    for col in [S26_SCHOOL_MNPS, S26_SCHOOL_NON_DAVIDSON,
                S26_SCHOOL_DAVIDSON_PRIV, S26_SCHOOL_CUSTOM]:
        if row[col] is not None and str(row[col]).strip():
            return str(row[col]).strip()
    return ""


def normalize_grade(raw_grade):
    """Convert '7th Grade' → '7th', or pass through as-is."""
    if raw_grade is None:
        return ""
    grade = str(raw_grade).strip()
    # Remove trailing " Grade" if present
    if grade.lower().endswith(" grade"):
        grade = grade[: -len(" grade")]
    return grade


def parse_day_preferences(raw_prefs):
    """Parse semicolon-separated day preferences into a list of 4 days.

    Input: 'Tuesday;Wednesday;Thursday;Monday'
    Output: ['Tuesday', 'Wednesday', 'Thursday', 'Monday']
    """
    if raw_prefs is None:
        return ["", "", "", ""]
    raw = str(raw_prefs).strip().strip("'")
    days = [d.strip() for d in raw.split(";") if d.strip()]
    # Pad to 4 entries
    while len(days) < 4:
        days.append("")
    return days[:4]


def convert_row(row):
    """Convert a single S26 teacher row to a tea_PADDED.csv row dict."""
    out = {h: "" for h in OUTPUT_HEADERS}

    # Basic teacher info
    out["Timestamp"] = ""
    out["Email Address"] = str(row[S26_TEACHER_EMAIL] or "").strip()
    out["Preferred Title"] = str(row[S26_TITLE] or "").strip()
    out["Name"] = str(row[S26_TEACHER_NAME] or "").strip()
    out["Cell Phone Number"] = str(row[S26_TEACHER_PHONE] or "").strip()
    out["Alternate Contact"] = ""
    out["School"] = get_school(row)
    out["School Phone Number"] = str(row[S26_SCHOOL_PHONE] or "").strip()
    out["School Extension Number"] = str(row[S26_SCHOOL_EXT] or "").strip()
    if out["School Extension Number"].lower() in ("none", "na", "n/a"):
        out["School Extension Number"] = ""

    num_classes = int(row[S26_NUM_CLASSES])
    out["Number of Classes"] = str(num_classes)

    grade = normalize_grade(row[S26_GRADE])
    day_prefs = parse_day_preferences(row[S26_DAY_PREF])

    teacher_name = out["Name"]

    # Fill in each class's columns in the "Class X of N" group
    for class_idx in range(num_classes):
        class_num = class_idx + 1
        tag = f"Class {class_num} of {num_classes}"

        # Grade
        grade_key = f"Grade ({tag})"
        if grade_key in out:
            out[grade_key] = grade

        # Day preferences (same for all classes of this teacher)
        for pref_idx, pref_label in enumerate(["1st", "2nd", "3rd", "4th"]):
            key = f"Days ({tag}) [{pref_label} Preference]"
            if key in out:
                out[key] = day_prefs[pref_idx]

        # Start/End times
        start_col, end_col, students_col = S26_CLASS_COLS[class_idx]
        start_time = normalize_time(row[start_col])
        end_time = normalize_time(row[end_col])

        if start_time is None or end_time is None:
            print(f"  WARNING: {teacher_name} class {class_num}: "
                  f"start={repr(row[start_col])}, end={repr(row[end_col])}")

        start_key = f"Start Time ({tag})"
        end_key = f"End Time ({tag})"
        if start_key in out:
            out[start_key] = start_time or ""
        if end_key in out:
            out[end_key] = end_time or ""

        # Number of students
        students = row[students_col]
        if tag == "Class 1 of 3":
            students_key = f"Number of Students  ({tag})"
        else:
            students_key = f"Number of Students ({tag})"
        if students_key in out and students is not None:
            out[students_key] = f"{float(students):.1f}"

    return out


def main():
    input_path = sys.argv[1] if len(sys.argv) > 1 else "S26 Teacher App Data.xlsx"
    output_path = sys.argv[2] if len(sys.argv) > 2 else "data/classrooms.csv"

    print(f"Reading S26 teacher data from: {input_path}")
    wb = openpyxl.load_workbook(input_path, read_only=True)
    ws = wb.active

    rows = list(ws.iter_rows(min_row=2, values_only=True))
    print(f"Found {len(rows)} rows")

    converted = []
    skipped = 0
    for row in rows:
        # Skip rows without teacher name or number of classes
        if row[S26_TEACHER_NAME] is None or row[S26_NUM_CLASSES] is None:
            skipped += 1
            continue
        print(f"Converting: {row[S26_TEACHER_NAME]}")
        converted.append(convert_row(row))

    print(f"\nConverted {len(converted)} teachers ({skipped} skipped)")

    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_HEADERS)
        writer.writeheader()
        writer.writerows(converted)

    print(f"Wrote output to: {output_path}")
    wb.close()


if __name__ == "__main__":
    main()

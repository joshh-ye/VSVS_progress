"""
Converts the "VSVS Teacher Application" Excel export (Microsoft Forms) into
the classrooms.csv format expected by the VSVS Scheduler (ClassDataUploader).

Usage:
    python convert_s26_teacher.py [input.xlsx] [output.csv] [--from YYYY-MM-DD] [--to YYYY-MM-DD]
                                  [--overrides data/teacher_overrides.json]

Defaults:
    input:      data/VSVS Teacher Application.xlsx
    output:     data/classrooms.csv
    window:     2026-05-01 .. 2026-09-30  (teachers apply over the summer for the fall cycle)
    overrides:  data/teacher_overrides.json

Scheduling policy this implements
---------------------------------
1. Every class period a teacher lists gets its own VSVS team. One teacher row
   in the export becomes N classroom rows for the scheduler (one per period),
   each with its own start/end time.
2. The sorter cannot reason about "these times on X day, those times on Y day"
   (A/B or block schedules), "8:15 or 11:00", or several periods typed into one
   cell. IT has to decide on ONE concrete schedule for every team requested.
   This script:
     * auto-splits a cell like "10:10, 11:25, 1:20" / "11:20, 12:30, 2:30" into
       separate periods when the counts line up with the requested class count,
     * otherwise takes the first time it can find and prints a loud
       "NEEDS IT DECISION" warning listing the raw text,
     * and applies data/teacher_overrides.json, where IT records the decision
       (exact periods and/or the days that schedule is valid on) so the export
       can be re-converted at any time without re-editing the csv by hand.
"""

import sys
import csv
import json
import re
import os
from datetime import datetime
import openpyxl


# --- Excel column indices (0-based) ---
S26_START_TIME_COL = 1  # submission "Start time", used to select the cycle
S26_PROGRAM = 17
S26_TITLE = 43
S26_TEACHER_NAME = 44
S26_TEACHER_EMAIL = 45
S26_TEACHER_PHONE = 46
S26_SCHOOL_PHONE = 47
S26_SCHOOL_EXT = 48
S26_DAY_PREF = 52
S26_GRADE = 53
S26_NOTES = 54
S26_NUM_CLASSES = 55

# Schools can come from one of several columns depending on type
S26_SCHOOL_MNPS = 6
S26_SCHOOL_NON_DAVIDSON = 7
S26_SCHOOL_DAVIDSON_PRIV = 8
S26_SCHOOL_CUSTOM = 9

# Per-class columns: (start_time, end_time, num_students, info)
S26_CLASS_COLS = [
    (56, 57, 58, 59),   # Class 1
    (61, 62, 63, 64),   # Class 2
    (66, 67, 68, 69),   # Class 3
    (71, 72, 73, 74),   # Class 4
    (76, 77, 78, 79),   # Class 5
    (81, 82, 83, 84),   # Class 6
]
MAX_CLASSES = 6

LOCAL_CLASSROOM_PROGRAM = "VSVS Local Classroom Program"
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday"]

DEFAULT_INPUT = "data/VSVS Teacher Application.xlsx"
DEFAULT_OUTPUT = "data/classrooms.csv"
DEFAULT_OVERRIDES = "data/teacher_overrides.json"
DEFAULT_WINDOW_START = "2026-05-01"
DEFAULT_WINDOW_END = "2026-09-30"

TIME_RE = re.compile(r'(\d{1,2})[:.](\d{2})\s*(am|pm|a\.m\.|p\.m\.)?', re.IGNORECASE)
AMBIGUOUS_RE = re.compile(r'\b(or|and|mon|tue|wed|thu|fri|monday|tuesday|wednesday|thursday|friday|depends)\b',
                          re.IGNORECASE)


def build_output_headers():
    """Build the header list matching the classrooms.csv format."""
    headers = [
        "Timestamp", "Email Address", "Preferred Title", "Name",
        "Cell Phone Number", "Alternate Contact", "School",
        "School Phone Number", "School Extension Number", "Number of Classes",
    ]
    for total in range(1, MAX_CLASSES + 1):
        for class_num in range(1, total + 1):
            tag = f"Class {class_num} of {total}"
            headers.append(f"Grade ({tag})")
            headers.append(f"Days ({tag}) [1st Preference]")
            headers.append(f"Days ({tag}) [2nd Preference]")
            headers.append(f"Days ({tag}) [3rd Preference]")
            headers.append(f"Days ({tag}) [4th Preference]")
            headers.append(f"Start Time ({tag})")
            headers.append(f"End Time ({tag})")
            headers.append(f"Number of Students ({tag})")
    headers.append("Are there any important things we need to know about your classes or your school?")
    return headers


OUTPUT_HEADERS = build_output_headers()


def clean(value, default=""):
    if value is None:
        return default
    text = str(value).strip()
    return default if text in ("", "None") else text


def format_time(hour, minute, ampm):
    """Return 'HH:MM:SS AM/PM' for a parsed time; infers AM/PM for school hours."""
    if ampm:
        ampm = ampm.replace(".", "").upper()
    elif hour == 12 or 1 <= hour <= 6:
        ampm = "PM"
    else:
        ampm = "AM"
    return f"{hour:02d}:{minute:02d}:00 {ampm}"


def find_times(raw):
    """All 'HH:MM:SS AM/PM' times found in a free-text cell, in order."""
    return [format_time(int(h), int(m), ap) for h, m, ap in TIME_RE.findall(raw)]


def is_ambiguous(raw):
    return bool(AMBIGUOUS_RE.search(raw))


def get_school(row):
    for col in [S26_SCHOOL_MNPS, S26_SCHOOL_NON_DAVIDSON, S26_SCHOOL_DAVIDSON_PRIV, S26_SCHOOL_CUSTOM]:
        if clean(row[col]):
            return clean(row[col])
    return ""


def normalize_grade(raw_grade):
    grade = clean(raw_grade)
    if grade.lower().endswith(" grade"):
        grade = grade[: -len(" grade")]
    return grade


def parse_day_preferences(raw_prefs):
    """'Tuesday;Wednesday;Thursday;Monday' -> ['Tuesday', 'Wednesday', 'Thursday', 'Monday']"""
    raw = clean(raw_prefs).strip("'")
    days = [d.strip() for d in raw.split(";") if d.strip() in WEEKDAYS]
    while len(days) < 4:
        days.append("")
    return days[:4]


def parse_periods(row, requested, teacher_name, warnings):
    """Turn the per-class time cells into a list of concrete periods.

    Returns a list of dicts {start, end, students, info}. Applies policy #2:
    every team must have exactly one start and one end time.
    """
    periods = []
    for class_idx, (start_col, end_col, students_col, info_col) in enumerate(S26_CLASS_COLS):
        if len(periods) >= requested:
            break
        raw_start, raw_end = clean(row[start_col]), clean(row[end_col])
        if not raw_start and not raw_end:
            continue
        students = clean(row[students_col])
        info = clean(row[info_col])
        starts, ends = find_times(raw_start), find_times(raw_end)
        remaining = requested - len(periods)

        if not starts or not ends:
            warnings.append(f"{teacher_name} class {class_idx + 1}: could not parse times "
                            f"start={raw_start!r} end={raw_end!r} -- SKIPPED, NEEDS IT DECISION")
            continue

        if len(starts) == len(ends) > 1 and len(starts) <= remaining and not is_ambiguous(raw_start + raw_end):
            # Several periods typed into one cell ("10:10, 11:25, 1:20").
            warnings.append(f"{teacher_name} class {class_idx + 1}: split {raw_start!r} / {raw_end!r} "
                            f"into {len(starts)} periods")
            for s, e in zip(starts, ends):
                periods.append({"start": s, "end": e, "students": students, "info": info})
            continue

        if len(starts) > 1 or len(ends) > 1 or is_ambiguous(raw_start + " " + raw_end):
            warnings.append(f"{teacher_name} class {class_idx + 1}: alternate/conditional schedule "
                            f"start={raw_start!r} end={raw_end!r} -- using {starts[0]}-{ends[0]}. "
                            f"NEEDS IT DECISION (add an entry to the overrides file)")
        periods.append({"start": starts[0], "end": ends[0], "students": students, "info": info})
    return periods


def apply_override(override, periods, day_prefs, teacher_name, warnings):
    """Apply an IT decision from the overrides file."""
    if not override:
        return periods, day_prefs
    warnings.append(f"{teacher_name}: applied override ({override.get('note', 'no note')})")
    if "classes" in override:
        periods = []
        for c in override["classes"]:
            starts, ends = find_times(str(c["start"])), find_times(str(c["end"]))
            if len(starts) != 1 or len(ends) != 1:
                raise ValueError(f"override for {teacher_name}: bad time {c}")
            periods.append({"start": starts[0], "end": ends[0],
                            "students": str(c.get("students", "")), "info": c.get("info", "")})
    if "days" in override:
        days = [d for d in override["days"] if d in WEEKDAYS]
        while len(days) < 4:
            days.append("")
        day_prefs = days[:4]
    return periods, day_prefs


def convert_row(row, override, warnings):
    """Convert a single teacher row to a classrooms.csv row dict (one column group per period)."""
    out = {h: "" for h in OUTPUT_HEADERS}
    submitted = row[S26_START_TIME_COL]
    out["Timestamp"] = submitted.strftime("%m/%d/%Y %H:%M:%S") if submitted else ""
    out["Email Address"] = clean(row[S26_TEACHER_EMAIL])
    out["Preferred Title"] = clean(row[S26_TITLE])
    out["Name"] = clean(row[S26_TEACHER_NAME])
    out["Cell Phone Number"] = clean(row[S26_TEACHER_PHONE])
    out["School"] = get_school(row)
    out["School Phone Number"] = clean(row[S26_SCHOOL_PHONE])
    ext = clean(row[S26_SCHOOL_EXT])
    out["School Extension Number"] = "" if ext.lower() in ("none", "na", "n/a") else ext
    out[OUTPUT_HEADERS[-1]] = clean(row[S26_NOTES])

    teacher_name = out["Name"]
    try:
        requested = int(float(clean(row[S26_NUM_CLASSES], "0")))
    except ValueError:
        requested = 0
    requested = max(1, min(requested, MAX_CLASSES))

    periods = parse_periods(row, requested, teacher_name, warnings)
    day_prefs = parse_day_preferences(row[S26_DAY_PREF])
    periods, day_prefs = apply_override(override, periods, day_prefs, teacher_name, warnings)

    if len(periods) != requested:
        warnings.append(f"{teacher_name}: requested {requested} teams but {len(periods)} concrete periods "
                        f"were produced")
    if not periods:
        return None
    periods = periods[:MAX_CLASSES]

    grade = normalize_grade(row[S26_GRADE])
    total = len(periods)
    out["Number of Classes"] = str(total)
    for idx, period in enumerate(periods):
        tag = f"Class {idx + 1} of {total}"
        out[f"Grade ({tag})"] = grade
        for pref_idx, pref_label in enumerate(["1st", "2nd", "3rd", "4th"]):
            out[f"Days ({tag}) [{pref_label} Preference]"] = day_prefs[pref_idx]
        out[f"Start Time ({tag})"] = period["start"]
        out[f"End Time ({tag})"] = period["end"]
        out[f"Number of Students ({tag})"] = period["students"]
    return out


def load_overrides(path):
    if not path or not os.path.isfile(path):
        return {}
    with open(path) as f:
        data = json.load(f)
    # keyed by lower-cased teacher email; also allow teacher name as the key
    return {str(k).strip().lower(): v for k, v in data.items() if not str(k).startswith("_")}


def find_override(overrides, row):
    for key in (clean(row[S26_TEACHER_EMAIL]), clean(row[S26_TEACHER_NAME])):
        if key and key.lower() in overrides:
            return overrides[key.lower()]
    return None


def parse_args(argv):
    positional = []
    window_start, window_end, overrides = DEFAULT_WINDOW_START, DEFAULT_WINDOW_END, DEFAULT_OVERRIDES
    i = 0
    while i < len(argv):
        if argv[i] == "--from":
            window_start = argv[i + 1]
            i += 2
        elif argv[i] == "--to":
            window_end = argv[i + 1]
            i += 2
        elif argv[i] == "--overrides":
            overrides = argv[i + 1]
            i += 2
        else:
            positional.append(argv[i])
            i += 1
    return (positional[0] if len(positional) > 0 else DEFAULT_INPUT,
            positional[1] if len(positional) > 1 else DEFAULT_OUTPUT,
            datetime.strptime(window_start, "%Y-%m-%d"),
            datetime.strptime(window_end, "%Y-%m-%d").replace(hour=23, minute=59, second=59),
            overrides)


def main():
    input_path, output_path, window_start, window_end, overrides_path = parse_args(sys.argv[1:])
    overrides = load_overrides(overrides_path)

    print(f"Reading teacher data from: {input_path}")
    print(f"Keeping Local Classroom submissions between {window_start.date()} and {window_end.date()}")
    if overrides:
        print(f"Loaded {len(overrides)} IT overrides from {overrides_path}")
    wb = openpyxl.load_workbook(input_path, read_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    print(f"Found {len(rows)} rows")

    converted = []
    warnings = []
    skipped_window = skipped_program = skipped_blank = 0
    seen = {}
    for row in rows:
        submitted = row[S26_START_TIME_COL]
        if submitted is None or not (window_start <= submitted <= window_end):
            skipped_window += 1
            continue
        if not clean(row[S26_PROGRAM]).startswith(LOCAL_CLASSROOM_PROGRAM):
            skipped_program += 1
            continue
        if not clean(row[S26_TEACHER_NAME]) or not clean(row[S26_NUM_CLASSES]):
            skipped_blank += 1
            continue
        key = (clean(row[S26_TEACHER_EMAIL]).lower() or clean(row[S26_TEACHER_NAME]).lower())
        if key in seen:
            if submitted <= seen[key][0]:
                continue
            warnings.append(f"{clean(row[S26_TEACHER_NAME])}: duplicate submission, kept the newer one")
        out = convert_row(row, find_override(overrides, row), warnings)
        if out is None:
            continue
        seen[key] = (submitted, out)

    converted = [entry for _, entry in sorted(seen.values(), key=lambda pair: pair[0])]
    total_teams = sum(int(r["Number of Classes"]) for r in converted)

    print(f"\nConverted {len(converted)} teachers / {total_teams} teams "
          f"({skipped_window} outside the date window, {skipped_program} other programs, {skipped_blank} blank)")
    if warnings:
        print("\nData notes (review the ones marked NEEDS IT DECISION):")
        for w in warnings:
            print("  -", w)

    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_HEADERS)
        writer.writeheader()
        writer.writerows(converted)
    print(f"\nWrote output to: {output_path}")
    wb.close()


if __name__ == "__main__":
    main()

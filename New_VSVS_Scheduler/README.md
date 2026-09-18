# VSVS Scheduler
Project started October 2019

[`Authors`](docs/authors.txt)

**Description**: Imports data from `data/classrooms.csv`, `data/individuals.csv`, and `data/partners.csv`and assigns
 volunteers to groups. Outputs results in results/assignments.csv.

**For new IT Members**: [`Onboarding Guide`](docs/OnboardingNewITMembersx.md)
<hr>

## Getting Started

In order to run this program, you will first need to prepare three input files. Currently, these three input files
 come from the Google Forms we are using as the applications. Click on the following file names to get specifics
  about the specifications of each input file.
1. [`data/classrooms.csv`](data/classrooms.md)
2. [`data/individuals.csv`](data/individuals.md)
3. [`data/partners.csv`](data/partners.md)

<details><summary>Detailed Instructions on Generating Input Files</summary>
<p>

Before running:
  1. Export the responses to the individual application to csv and call it individuals.csv
  2. Export the responses to the partner application to csv and call it partners.csv
  3. Copy and paste (don't export) the classroom table from Access with headings and call it classrooms.csv (or manually collate responses from teacher sign up form)
  4. Place individuals.csv, partners.csv, and classrooms.csv into the data directory of this program

</p>
</details>

Assuming there are no deviations from the format outlined above, the program can be run through the main method in
 `src/main.py`. Assuming successful operations, there will be one output file generated: `results/assignments.csv
 `. If the `results/` directory does not exist, the program will create it for you.
 
**Note:** If you make any changes, be sure to add unit tests for any new code. Read [this documentation](data/automated_testing.md) for more information. Tests are run on each
commit through GitHub Actions. The badge at the top of this README tells us if tests are passing or failing.
 
## Repository Structure

This repository has/will have the following files:
```
- data/ (input csv files)
    - classrooms.csv
    - individuals.csv
    - partners.csv
- docs/
    - (various markdown files for more specific documentation)
- results/ (outputs generated from program)
    - assignments.csv
- src/
    - assign.py (functions for assigning volunteers, partners, drivers, etc)
    - classroom.py (contains the Classroom class)
    - convertSchedule.py (functions for creating schedule arrays and converting to military time)
    - globalAttributes.py (list of constants)
    - main.py (sorting algorithm, handle input + output files)
    - volunteer.py (contains the Volunteer class) 
```


## Scheduler Improvements (Aug 2026)

The matching algorithm had a bug where the "most constrained first" sorting
heuristic never reset its per-volunteer/per-classroom counts between
assignment rounds. Fixing that, looping the catch-all round to a fixed point
and adding `results/diagnostics.csv` took the S26 sort rate from 51% to 80%.

## Fall 2026 policy and rewrite (Sep 2026)

### Scheduling policy

1. **Every class period is its own VSVS team.** Teachers list each period
   (1st period, 2nd period, ...) with its own start/end time; the scheduler
   builds one team per period. All of a teacher's teams are scheduled on the
   same weekday, chosen from the teacher's ranked day preferences.
2. **The sorter needs one concrete schedule per team.** A/B or block schedules
   ("these times on Mon/Tue, those times on Thu"), "8:15 or 11:00", or several
   periods typed into one cell cannot be resolved by the program. IT decides,
   and records the decision in `data/teacher_overrides.json` (exact periods
   and/or the only days that schedule is valid on). `convert_s26_teacher.py`
   prints `NEEDS IT DECISION` for every row that still needs one.

### Workflow

```bash
# 1. Export both Microsoft Forms to data/VSVS Volunteer Application.xlsx and
#    data/VSVS Teacher Application.xlsx, then convert the current cycle:
python convert_s26.py            # Aug 1 - Sep 30 2026 Local Classroom applicants -> data/individuals.csv + data/partners.csv
python convert_s26_teacher.py    # May 1 - Sep 30 2026 Local Classroom teachers   -> data/classrooms.csv
#    (use --from / --to YYYY-MM-DD to pick another cycle)

# 2. Sort
python vsvs_scheduler/main.py                 # writes results/assignments.csv, unassigned.csv, diagnostics.csv
python vsvs_scheduler/main.py --travel 0      # no travel buffer
python vsvs_scheduler/main.py --per-class-days  # allow a teacher's periods on different days
python vsvs_scheduler/main.py --interactive   # old prompt-for-paths behaviour
```

### What changed in the matcher

* `Schedule` is now a set of 15-minute slots; a volunteer can make a class if
  every slot from (start - travel_before) to (end + travel_after) is marked.
  The travel buffer is configurable (`--travel`, `--travel-before`,
  `--travel-after`; default 15 min each side) instead of a hard-coded 60
  minutes after the class.
* The day for each teacher is chosen by a search over their ranked preferences
  (coordinate descent from several starting points), instead of trying the
  first preference and only rotating classrooms that failed.
* Placement opens teams most-constrained-first, tops up, moves members to make
  room for stranded volunteers, and borrows surplus members to open more teams.
* Partner requests from the volunteer form are honoured when possible; a
  group that cannot be placed together is split and its members placed
  individually (reported in the run output).
* `results/diagnostics.csv` classifies every unplaced volunteer as
  no schedule match on any of the teacher's days / feasible only on a day the
  teacher was not scheduled / feasible but no room.

### Result (Fall 2026 data: 162 volunteers, 14 teachers, 47 teams)

| travel buffer (before/after) | volunteers placed | teams formed |
|---|---|---|
| 60 / 0 (old behaviour) | 60% | 27 |
| 30 / 30 | 64% | 28 |
| 15 / 15 (default) | **80%** | 34 |
| 15 / 0 or 0 / 15 | 83-84% | 37-38 |
| 0 / 0 | 88% | 41 |

Before the rewrite the same data sorted at 44%. At the default buffer every
remaining unplaced volunteer has no class/day combination that fits their
marked availability at all, so further gains come from the sign-up form
(asking volunteers to include travel time in the blocks they mark, or
collecting more availability), not from the algorithm.

## To-do
 
### For Fall 2020:
 
- [x] Write this documentation
- [x] switch the order of inputs
- [x] assign at least one in person volunteer to each group - David
- [x] substitute drivers with in-person
- [x] delete stuff that has to do with drivers
- [x] run sorting program and validate results

### Testing Metrics:
- [ ] people can make classrooms they're assigned to
- [ ] groups are assigned together
- [ ] each group has at least one in-person
- [ ] see how many groups of <MAX there are

### For the Future:

- [ ] sort robotics?
- [ ] add global constants + change methods so scheduling times collected can be changed in the future (like constants for start time (7:15), time period (15 min), and periods collected (34))
- [ ] group_number == -1 means unassigned
- [ ] how many passengers to consider someone a driver? currently if passengers >= MAX_TEAM_SIZE. highest option on form is 4+, so if we change MAX_TEAM_SIZE to 5, no one will ever be a driver
- [ ] optimize scheduling more by adding TRAVEL_TIME constants for every school
- [x] checking for duplicate submissions - if people fill out twice (On Google Form, limit to 1 response)
- [ ] do something if classroom is more than hour long
- [ ] make a teacher sign up form with better data input and data validation
- [ ] add a lot of unit tests

### Possible To-do:
- [ ] The phone numbers have different formats. We could use this [package](https://pypi.org/project/phonenumbers/) to parse phone numbers.
- [ ] Add type annotations/docstrings to specify the type for each attribute
 
 

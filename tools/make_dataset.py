"""Creates a department-size sample dataset (made-up data) for testing and benchmarks.

Example: python tools/make_dataset.py data/samples/department --sections 12
"""
import argparse
import csv
import math
import os
import random

NAMES = ["Programming", "Databases", "Computer Networks", "Operating Systems", "Software Engineering",
         "Calculus", "Statistics", "Web Engineering", "Data Structures", "Digital Logic",
         "Information Security", "Technical Writing"]
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"]


def write(folder, name, header, rows):
    with open(os.path.join(folder, name), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def make(folder, sections, seed=7):
    """Each section gets 6 courses x 3 sessions; two of the courses need a lab."""
    rnd = random.Random(seed)
    os.makedirs(folder, exist_ok=True)
    section_rows = [[f"SEC-{i + 1:02d}", f"Section {i + 1}", rnd.choice([35, 40, 45])] for i in range(sections)]
    teacher_count = math.ceil(sections * 6 / 4)          # about 4 courses for each teacher
    teacher_rows = []
    for i in range(teacher_count):
        pref = ""
        if i % 3 == 0:                                    # every third teacher prefers some days
            pref = ";".join(sorted(rnd.sample(DAYS, 3), key=DAYS.index))
        teacher_rows.append([f"T{i + 1:02d}", f"Teacher {i + 1}", 4, pref])
    courses = []
    for s in range(sections):
        for k, name in enumerate(rnd.sample(NAMES, 6)):
            n = len(courses)
            courses.append([f"C{n + 1:03d}", name, f"T{n % teacher_count + 1:02d}", section_rows[s][0], int(k < 2), 3, ""])
    labs = math.ceil(sections * 6 * 1.3 / 30)             # rooms are about 77% full
    halls = math.ceil(sections * 12 * 1.3 / 30)
    rooms = [[f"R{i + 1:02d}", f"Room {i + 1}", 0, 50] for i in range(halls)]
    rooms += [[f"LAB{i + 1:02d}", f"Computer Lab {i + 1}", 1, 50] for i in range(labs)]
    write(folder, "courses.csv", ["course_id", "course_name", "teacher_id", "section_id", "requires_lab",
                                  "sessions_per_week", "preferred_slots"], courses)
    write(folder, "teachers.csv", ["teacher_id", "teacher_name", "max_per_day", "preferred_slots"], teacher_rows)
    write(folder, "sections.csv", ["section_id", "section_name", "students"], section_rows)
    write(folder, "rooms.csv", ["room_id", "room_name", "is_lab", "capacity"], rooms)
    write(folder, "rules.csv", ["rule", "weight"], [["preferred_time", 5], ["student_gap", 3], ["same_day_course", 4],
                                                    ["teacher_overload", 4], ["last_slot", 1], ["lab_misuse", 1]])
    return len(courses) * 3


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder")
    ap.add_argument("--sections", type=int, default=12)
    a = ap.parse_args()
    print(make(a.folder, a.sections), "sessions written to", a.folder)

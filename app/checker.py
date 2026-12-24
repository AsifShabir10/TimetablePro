"""Checks a finished timetable. Written separately from the C++ engine, so each one tests the other."""
from collections import defaultdict

from storage import DAYS, TIMES, slot_set


def check(rows, tables, rules):
    """Returns (clashes, warnings). Each item has a type, a text, its points and the session numbers."""
    teachers = {t["teacher_id"]: t for t in tables["teachers"]}
    courses = {c["course_id"]: c for c in tables["courses"]}
    students = {s["section_id"]: int(s["students"]) for s in tables["sections"]}
    rooms = {r["room_id"]: r for r in tables["rooms"]}
    clashes, warnings = [], []

    def warn(kind, rule, count, text, ids):
        if count > 0 and rules[rule] > 0:
            warnings.append({"type": kind, "text": text, "points": count * rules[rule], "sessions": ids})

    def name(r):
        return f"{r['course_id']} ({r['section_id']})"

    # --- Hard rules: nobody and nothing in two places at the same time
    for kind, column in (("Teacher", "teacher_id"), ("Section", "section_id"), ("Room", "room_id")):
        groups = defaultdict(list)
        for r in rows:
            groups[(r["day"], r["slot_time"], r[column])].append(r)
        for (day, time, who), same in groups.items():
            for i, a in enumerate(same):
                for b in same[i + 1:]:
                    clashes.append({"type": kind, "text": f"{kind} {who} has two classes on {day} {time}: {name(a)} and {name(b)}",
                                    "sessions": [a["session_id"], b["session_id"]]})
    for r in rows:
        room = rooms.get(r["room_id"])
        ids, when = [r["session_id"]], f"on {r['day']} {r['slot_time']}"
        is_lab = room["is_lab"] if room else r["is_lab_room"]
        if r["is_lab_course"] == "1" and is_lab != "1":
            clashes.append({"type": "Lab", "text": f"{name(r)} needs a lab but is in {r['room_name']} {when}", "sessions": ids})
        size = students.get(r["section_id"], 0)
        if room and int(room["capacity"]) < size:
            clashes.append({"type": "Capacity", "text": f"{r['room_name']} has {room['capacity']} seats but {name(r)} has {size} students, {when}",
                            "sessions": ids})
        # --- Soft rules for a single class
        pref = slot_set(courses.get(r["course_id"], {}).get("preferred_slots"))
        pref = pref or slot_set(teachers.get(r["teacher_id"], {}).get("preferred_slots"))
        warn("Preferred time", "preferred_time", int(bool(pref) and (r["day"], r["slot_time"]) not in pref),
             f"{name(r)} is outside the preferred times of {r['teacher_id']} {when}", ids)
        warn("Last hour", "last_slot", int(r["slot_time"] == TIMES[-1]), f"{name(r)} is in the last hour {when}", ids)
        warn("Lab used", "lab_misuse", int(r["is_lab_course"] != "1" and is_lab == "1"),
             f"{name(r)} is a lecture but uses {r['room_name']} {when}", ids)

    # --- Soft rules for a whole day
    by_section, by_teacher, by_course = defaultdict(list), defaultdict(list), defaultdict(list)
    for r in rows:
        by_section[(r["section_id"], r["day"])].append(r)
        by_teacher[(r["teacher_id"], r["day"])].append(r)
        by_course[(r["course_id"], r["day"])].append(r)
    for (section, day), items in by_section.items():
        used = sorted({TIMES.index(r["slot_time"]) for r in items})
        free = used[-1] - used[0] + 1 - len(used)
        warn("Free hours", "student_gap", free, f"{section} has {free} free hour(s) between classes on {day}", [r["session_id"] for r in items])
    for (course, day), items in by_course.items():
        warn("Same day", "same_day_course", len(items) - 1, f"{course} is held {len(items)} times on {day}", [r["session_id"] for r in items])
    for (teacher, day), items in by_teacher.items():
        limit = int(teachers.get(teacher, {}).get("max_per_day") or 4)
        warn("Teacher load", "teacher_overload", len(items) - limit,
             f"{teacher} has {len(items)} classes on {day} (maximum {limit})", [r["session_id"] for r in items])
    return clashes, warnings


def free_room(rows, tables, session, day, time):
    """A suitable room that is free at that time; the smallest one that fits. None if there is none."""
    busy = {r["room_id"] for r in rows if r["day"] == day and r["slot_time"] == time and r is not session}
    size = {s["section_id"]: int(s["students"]) for s in tables["sections"]}.get(session["section_id"], 0)
    fits = [r for r in tables["rooms"] if r["room_id"] not in busy and int(r["capacity"]) >= size
            and (session["is_lab_course"] != "1" or r["is_lab"] == "1")]
    return min(fits, key=lambda r: (r["is_lab"] != session["is_lab_course"], int(r["capacity"])), default=None)


def sort_key(row):
    return DAYS.index(row["day"]), TIMES.index(row["slot_time"]), row["room_id"]

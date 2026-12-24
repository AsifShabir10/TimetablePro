"""Reads, checks and saves the input tables (CSV files in the data folder)."""
import csv
import io
import os
import re
import shutil

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"]
TIMES = ["08:30-09:30", "09:30-10:30", "10:30-11:30", "11:30-12:30", "13:30-14:30", "14:30-15:30"]
TOTAL_SLOTS = len(DAYS) * len(TIMES)

# Table -> columns. The first column is the ID.
TABLES = {
    "courses": ["course_id", "course_name", "teacher_id", "section_id", "requires_lab", "sessions_per_week", "preferred_slots"],
    "teachers": ["teacher_id", "teacher_name", "max_per_day", "preferred_slots"],
    "sections": ["section_id", "section_name", "students"],
    "rooms": ["room_id", "room_name", "is_lab", "capacity"],
}
NUMBERS = {"sessions_per_week": (1, 10), "max_per_day": (1, 6), "students": (1, 1000), "capacity": (1, 1000)}
YES_NO = {"requires_lab", "is_lab"}
RULES = ["preferred_time", "student_gap", "same_day_course", "teacher_overload", "last_slot", "lab_misuse"]


class DataError(Exception):
    """A problem the user can fix; its text is shown on the page."""


def label(column):
    return column.replace("_", " ").capitalize().replace(" id", " ID")


def write_csv(path, header, rows):
    """Writes to a temporary file first, so a failure can never leave a half-written table."""
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def clean_slots(text):
    """'Mon1; Mon2;Wed' -> 'Mon1;Mon2;Wed'. An unknown slot is an error."""
    out = []
    for part in str(text or "").split(";"):
        part = part.strip()
        if not part:
            continue
        if not re.fullmatch(r"(Mon|Tue|Wed|Thu|Fri)[1-6]?", part):
            raise DataError(f"Unknown preferred slot '{part}'. Use Mon1 to Fri6, or a day such as Mon.")
        if part not in out:
            out.append(part)
    return ";".join(out)


def slot_set(text):
    """'Mon1;Wed' -> set of (day, time) pairs."""
    result = set()
    for part in clean_slots(text).split(";"):
        if part:
            times = [TIMES[int(part[3]) - 1]] if len(part) == 4 else TIMES
            result.update((part[:3], t) for t in times)
    return result


def clean_row(table, raw):
    """Checks one row and returns it with tidy values."""
    row = {}
    for i, col in enumerate(TABLES[table]):
        value = " ".join(str(raw.get(col) if raw.get(col) is not None else "").split())
        if col == "preferred_slots":
            value = clean_slots(value)
        elif col in YES_NO:
            if value.lower() not in ("1", "0", "true", "false", "yes", "no", ""):
                raise DataError(f"{label(col)} must be 1 or 0.")
            value = "1" if value.lower() in ("1", "true", "yes") else "0"
        elif col in NUMBERS:
            lo, hi = NUMBERS[col]
            if not re.fullmatch(r"[0-9]{1,4}", value) or not lo <= int(value) <= hi:
                raise DataError(f"{label(col)} must be a whole number from {lo} to {hi}.")
            value = str(int(value))
        else:
            if not value:
                raise DataError(f"{label(col)} is required.")
            if len(value) > (30 if col.endswith("_id") else 80):
                raise DataError(f"{label(col)} is too long.")
        row[col] = value
    return row


class Store:
    def __init__(self, folder):
        self.folder = folder

    def path(self, name):
        return os.path.join(self.folder, name + ".csv")

    def table(self, name):
        return read_csv(self.path(name))

    def tables(self):
        return {name: self.table(name) for name in TABLES}

    def _check_table(self, table, rows, others):
        key = TABLES[table][0]
        seen = set()
        for r in rows:
            if r[key].lower() in seen:
                raise DataError(f"{label(key)} '{r[key]}' is used twice.")
            seen.add(r[key].lower())
        if table == "courses":
            for col, other in (("teacher_id", "teachers"), ("section_id", "sections")):
                known = {r[col] for r in others[other]}
                for r in rows:
                    if r[col] not in known:
                        raise DataError(f"Course {r['course_id']}: {label(col)} '{r[col]}' does not exist. Add it first.")
        elif table in ("teachers", "sections"):
            left = {r[key] for r in rows}
            used = sorted(c["course_id"] for c in others["courses"] if c[key] not in left)
            if used:
                raise DataError(f"Still used by course {', '.join(used[:5])}. Change or delete the course first.")

    def save_table(self, table, rows):
        rows = [clean_row(table, r) for r in rows]
        self._check_table(table, rows, self.tables())
        write_csv(self.path(table), TABLES[table], rows)

    def save_row(self, table, raw, original_id=None):
        """Adds a row, or replaces the row whose ID is original_id."""
        row, key, rows = clean_row(table, raw), TABLES[table][0], self.table(table)
        if original_id is None:
            rows.append(row)
        else:
            at = [i for i, r in enumerate(rows) if r[key] == original_id]
            if not at:
                raise DataError(f"'{original_id}' no longer exists. Reload the page.")
            rows[at[0]] = row
        self.save_table(table, rows)

    def delete_row(self, table, row_id):
        key, rows = TABLES[table][0], self.table(table)
        left = [r for r in rows if r[key] != row_id]
        if len(left) == len(rows):
            raise DataError(f"'{row_id}' no longer exists. Reload the page.")
        self.save_table(table, left)

    def import_csv(self, table, data):
        """Replaces a whole table with an uploaded CSV file."""
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise DataError("The file must be a CSV file saved as UTF-8.")
        reader = csv.DictReader(io.StringIO(text))
        missing = [c for c in TABLES[table] if c not in (reader.fieldnames or []) and c != "preferred_slots"]
        if missing:
            raise DataError("Missing column in the CSV file: " + ", ".join(missing))
        rows = []
        for r in reader:
            if any((v or "") if not isinstance(v, list) else v for v in r.values()):
                try:
                    rows.append(clean_row(table, r))
                except DataError as e:
                    raise DataError(f"Line {reader.line_num}: {e}")
        if not rows:
            raise DataError("The CSV file has no rows.")
        self.save_table(table, rows)
        return len(rows)

    def rules(self):
        saved = {r.get("rule"): r.get("weight") for r in self.table("rules")}
        return {name: int(saved.get(name) or 0) for name in RULES}

    def save_rules(self, weights):
        rows = []
        for name in RULES:
            value = str(weights.get(name, "")).strip()
            if not re.fullmatch(r"[0-9]{1,2}", value) or int(value) > 20:
                raise DataError(f"Weight of '{label(name)}' must be a whole number from 0 to 20.")
            rows.append({"rule": name, "weight": int(value)})
        write_csv(self.path("rules"), ["rule", "weight"], rows)

    def load_sample(self, sample_folder):
        for name in list(TABLES) + ["rules"]:
            shutil.copyfile(os.path.join(sample_folder, name + ".csv"), self.path(name))

    def problems(self):
        """Reasons why a clash-free timetable cannot exist. Checked before the engine starts."""
        t = self.tables()
        out = []
        if not t["courses"]:
            out.append("There are no courses.")
        if not t["rooms"]:
            out.append("There are no rooms.")
        if out:
            return out
        size = {s["section_id"]: int(s["students"]) for s in t["sections"]}
        load = {}
        lab_total = total = 0
        for c in t["courses"]:
            n = int(c["sessions_per_week"])
            total += n
            lab_total += n if c["requires_lab"] == "1" else 0
            for who in ("Teacher " + c["teacher_id"], "Section " + c["section_id"]):
                load[who] = load.get(who, 0) + n
            fits = [r for r in t["rooms"] if int(r["capacity"]) >= size[c["section_id"]]
                    and (c["requires_lab"] != "1" or r["is_lab"] == "1")]
            if not fits:
                kind = "lab" if c["requires_lab"] == "1" else "room"
                out.append(f"Course {c['course_id']}: no {kind} has space for {size[c['section_id']]} students.")
        out += [f"{who} has {n} classes a week, but a week has only {TOTAL_SLOTS} slots."
                for who, n in load.items() if n > TOTAL_SLOTS]
        labs = sum(r["is_lab"] == "1" for r in t["rooms"])
        if lab_total > labs * TOTAL_SLOTS:
            out.append(f"{lab_total} lab classes do not fit in {labs} lab(s). Add a lab.")
        if total > len(t["rooms"]) * TOTAL_SLOTS:
            out.append(f"{total} classes do not fit in {len(t['rooms'])} room(s). Add a room.")
        return out

"""TimetablePro web application (Flask). Start it with:  python app/app.py"""
import functools
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import threading

from flask import Flask, jsonify, render_template, request, send_file

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine_runner
from checker import check, free_room, sort_key
from pdf_export import make_pdf
from storage import DAYS, RULES, TABLES, TIMES, DataError, Store, read_csv, write_csv

BASE_DIR = engine_runner.BASE_DIR
app = Flask(__name__)
app.config.update(DATA_DIR=os.path.join(BASE_DIR, "data"), OUTPUT_DIR=os.path.join(BASE_DIR, "output"),
                  MAX_CONTENT_LENGTH=5 * 1024 * 1024)
app.json.sort_keys = False
lock = threading.RLock()             # one change at a time
generating = threading.Lock()        # one engine run at a time

COLUMNS = ["session_id", "day", "slot_time", "course_id", "course_name", "teacher_id", "section_id",
           "room_id", "room_name", "is_lab_course", "is_lab_room"]
SAMPLES = {"small": "Small sample (9 courses)", "department": "Department sample (72 courses)"}


def store():
    return Store(app.config["DATA_DIR"])


def out_path(name):
    return os.path.join(app.config["OUTPUT_DIR"], name)


def load_json(name, default):
    try:
        with open(out_path(name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(name, value):
    with open(out_path(name) + ".tmp", "w", encoding="utf-8") as f:
        json.dump(value, f)
    os.replace(out_path(name) + ".tmp", out_path(name))


def load_timetable():
    return read_csv(out_path("best_timetable.csv"))


def save_timetable(rows):
    os.makedirs(app.config["OUTPUT_DIR"], exist_ok=True)
    write_csv(out_path("best_timetable.csv"), COLUMNS, sorted(rows, key=sort_key))


def data_version():
    """Changes when the input tables change. Used to warn that the timetable is out of date."""
    h = hashlib.sha256()
    for name in list(TABLES) + ["rules"]:
        h.update(json.dumps(store().table(name)).encode())
    return h.hexdigest()[:16]


def report(rows):
    tables, rules = store().tables(), store().rules()
    clashes, warnings = check(rows, tables, rules)
    hard_weight = max(100, 20 * max(rules.values()))
    soft = sum(w["points"] for w in warnings)
    return {"clashes": clashes, "warnings": sorted(warnings, key=lambda w: -w["points"]),
            "soft_cost": soft, "cost": len(clashes) * hard_weight + soft}


def timetable_state():
    rows, meta = load_timetable(), load_json("run_meta.json", {})
    return {"rows": rows, "meta": meta, "report": report(rows), "can_undo": bool(load_json("undo.json", [])),
            "outdated": bool(rows) and meta.get("data_version") != data_version()}


def api(f):
    """Turns a DataError into a clear message for the page. Changes are done one at a time."""
    @functools.wraps(f)
    def wrapper(*args, **kwargs):
        try:
            with lock:
                return jsonify({"ok": True, **(f(*args, **kwargs) or {})})
        except DataError as e:
            return jsonify({"ok": False, "error": str(e)}), 400
    return wrapper


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise DataError("The request has no data.")
    return data


def number(data, name, lo, hi, kind=int):
    try:
        value = kind(data[name])
    except (KeyError, TypeError, ValueError):
        raise DataError(f"{name.replace('_', ' ').capitalize()} must be a number.")
    if not lo <= value <= hi:
        raise DataError(f"{name.replace('_', ' ').capitalize()} must be from {lo} to {hi}.")
    return value


@app.before_request
def only_this_site():
    """Another website open in the browser must not be able to change the data."""
    origin = request.headers.get("Origin")
    if request.method == "POST" and origin and origin != request.host_url.rstrip("/"):
        return jsonify({"ok": False, "error": "Request from another site was refused."}), 403


@app.errorhandler(Exception)
def unexpected(e):
    code = getattr(e, "code", 500)
    if not isinstance(code, int):
        code = 500
    if code == 500:
        app.logger.exception("Unexpected error")
    text = "The file is too large (5 MB maximum)." if code == 413 else getattr(e, "description", "Unexpected error. See the console window.")
    return jsonify({"ok": False, "error": text}), code


@app.get("/")
def index():
    return render_template("index.html", samples=SAMPLES)


@app.get("/api/state")
@api
def state():
    return {"days": DAYS, "times": TIMES, "tables": store().tables(), "rules": store().rules(),
            "cpu_count": os.cpu_count(), "timetable": timetable_state()}


# ---------- Data entry ----------
def known_table(table):
    if table not in TABLES:
        raise DataError("Unknown table.")


def data_answer():
    return {"tables": store().tables(), "rules": store().rules(), "timetable": timetable_state()}


@app.post("/api/data/<table>")
@api
def save_row(table):
    known_table(table)
    data = body()
    if not isinstance(data.get("row"), dict):
        raise DataError("The request has no row.")
    store().save_row(table, data["row"], data.get("original_id"))
    return data_answer()


@app.post("/api/data/<table>/delete")
@api
def delete_row(table):
    known_table(table)
    store().delete_row(table, str(body().get("id")))
    return data_answer()


@app.post("/api/data/<table>/import")
@api
def import_table(table):
    known_table(table)
    if "file" not in request.files:
        raise DataError("Choose a CSV file first.")
    count = store().import_csv(table, request.files["file"].read())
    return {"count": count, **data_answer()}


@app.get("/api/data/<table>/export")
def export_table(table):
    if table not in TABLES:
        return jsonify({"ok": False, "error": "Unknown table."}), 404
    return send_file(store().path(table), as_attachment=True, download_name=table + ".csv", mimetype="text/csv")


@app.post("/api/rules")
@api
def save_rules():
    store().save_rules(body())
    return data_answer()


@app.post("/api/sample")
@api
def load_sample():
    name = body().get("name")
    if name not in SAMPLES:
        raise DataError("Unknown sample.")
    store().load_sample(os.path.join(BASE_DIR, "data", "samples", name))
    return data_answer()


# ---------- Generate ----------
@app.post("/api/generate")
def generate():
    if not generating.acquire(blocking=False):
        return jsonify({"ok": False, "error": "A timetable is already being generated. Please wait."}), 409
    copy = tempfile.TemporaryDirectory()
    try:
        data = body()
        processes = number(data, "processes", 1, 32)
        options = {"exchanges": number(data, "exchanges", 0, 500), "spawn": number(data, "extra_workers", 0, 8)}
        if data.get("mode") == "iterations":
            options["iterations"] = number(data, "iterations", 1000, 100_000_000)
            timeout = 600
        else:
            options["time_limit"] = number(data, "seconds", 0.5, 300, float)
            timeout = options["time_limit"] + 60
        if data.get("seed") not in (None, ""):
            options["seed"] = number(data, "seed", 0, 2 ** 31)
        else:
            options["seed"] = int.from_bytes(os.urandom(3), "big")
        with lock:
            problems = store().problems()
            if problems:
                raise DataError("A clash-free timetable is not possible with this data:\n" + "\n".join(problems[:8]))
            version = data_version()
            for name in list(TABLES) + ["rules"]:  # the user may edit the data while the engine runs
                shutil.copyfile(store().path(name), os.path.join(copy.name, name + ".csv"))
        rows, meta = engine_runner.run(copy.name, processes, timeout, **options)
        meta["data_version"] = version
        with lock:
            save_timetable(rows)
            save_json("run_meta.json", meta)
            save_json("undo.json", [])
            return jsonify({"ok": True, "timetable": timetable_state()})
    except DataError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    finally:
        copy.cleanup()
        generating.release()


# ---------- Manual adjustment ----------
@app.post("/api/move")
@api
def move():
    """Moves one class. Without a room, the class keeps its room, or gets a free one if it is taken."""
    data, rows = body(), load_timetable()
    day, time = data.get("day"), data.get("slot_time")
    if day not in DAYS or time not in TIMES:
        raise DataError("Unknown day or time.")
    row = next((r for r in rows if r["session_id"] == str(data.get("session_id"))), None)
    if row is None:
        raise DataError("This class is no longer in the timetable. Reload the page.")
    tables, message = store().tables(), ""
    old = dict(row)
    if data.get("room_id"):
        room = next((r for r in tables["rooms"] if r["room_id"] == data["room_id"]), None)
        if room is None:
            raise DataError("Unknown room.")
    else:
        room = None
        if any(r is not row and r["room_id"] == row["room_id"] and r["day"] == day and r["slot_time"] == time for r in rows):
            room = free_room(rows, tables, row, day, time)
            message = f"{row['room_name']} is taken at that time. " + (f"Moved to {room['room_name']}." if room else "No other suitable room is free.")
    row.update(day=day, slot_time=time)
    if room:
        row.update(room_id=room["room_id"], room_name=room["room_name"], is_lab_room=room["is_lab"])
    if row != old:
        undo = load_json("undo.json", [])
        save_json("undo.json", (undo + [old])[-50:])
        save_timetable(rows)
    return {"message": message, "timetable": timetable_state()}


@app.post("/api/undo")
@api
def undo_move():
    undo, rows = load_json("undo.json", []), load_timetable()
    if not undo:
        raise DataError("There is nothing to undo.")
    old = undo.pop()
    save_timetable([old if r["session_id"] == old["session_id"] else r for r in rows])
    save_json("undo.json", undo)
    return {"timetable": timetable_state()}


# ---------- Export ----------
@app.get("/export/csv")
def export_csv():
    if not load_timetable():
        return jsonify({"ok": False, "error": "Generate a timetable first."}), 404
    return send_file(out_path("best_timetable.csv"), as_attachment=True, download_name="timetable.csv", mimetype="text/csv")


@app.get("/export/pdf")
def export_pdf():
    view, wanted = request.args.get("view", "section"), request.args.get("id", "")
    rows = load_timetable()
    if view not in ("teacher", "room", "section") or not rows:
        return jsonify({"ok": False, "error": "Generate a timetable first."}), 404
    names = {r[view + "_id"]: r[view + "_name"] for r in store().table(view + "s")}
    ids = sorted({r[view + "_id"] for r in rows})
    if wanted:
        ids = [i for i in ids if i == wanted]
    if not ids:
        return jsonify({"ok": False, "error": "There are no classes for this choice."}), 404
    groups = [(i, i if names.get(i, i) == i else f"{i} - {names[i]}") for i in ids]
    count = len(report(rows)["clashes"])
    pdf = make_pdf(rows, view, groups, "No clashes." if count == 0 else f"Attention: the whole timetable has {count} clash(es).")
    part = "_" + re.sub(r"[^A-Za-z0-9-]+", "_", wanted) if wanted else "s"
    return send_file(io.BytesIO(pdf), as_attachment=True, download_name=f"timetable_{view}{part}.pdf", mimetype="application/pdf")


if __name__ == "__main__":
    print("TimetablePro is running. Open http://127.0.0.1:5000 in your browser. Press Ctrl+C to stop.")
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), threaded=True)

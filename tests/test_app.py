"""Tests of the web application together with the real engine. Run:  python -m pytest tests -v"""
import csv
import io
import json
import os
import random
import shutil
import subprocess
import sys

import pytest

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(BASE, "app"))
import app as web
import engine_runner
from checker import check
from storage import DAYS, TIMES, DataError, Store


@pytest.fixture
def client(tmp_path):
    shutil.copytree(os.path.join(BASE, "data", "samples", "small"), tmp_path / "data")
    (tmp_path / "out").mkdir()
    web.app.config.update(DATA_DIR=str(tmp_path / "data"), OUTPUT_DIR=str(tmp_path / "out"))
    return web.app.test_client()


def generate(c, **extra):
    r = c.post("/api/generate", json={"processes": 2, "mode": "iterations", "iterations": 100000,
                                      "exchanges": 20, "extra_workers": 0, "seed": 1, **extra})
    return r.json


def run_engine(sample, processes, **options):
    return engine_runner.run(os.path.join(BASE, "data", "samples", sample), processes, 120, **options)


# ---------- Engine ----------
@pytest.mark.parametrize("processes", [1, 2, 4, 8])
def test_engine_no_clashes_and_every_class_placed(processes):
    rows, meta = run_engine("department", processes, iterations=300000, seed=5)
    store = Store(os.path.join(BASE, "data", "samples", "department"))
    clashes, warnings = check(rows, store.tables(), store.rules())
    assert meta["processes"] == processes and clashes == [] and meta["hard_clashes"] == 0
    # The Python checker is independent of the C++ cost function; both must agree.
    assert sum(w["points"] for w in warnings) == meta["soft_cost"] == meta["final_cost"]
    want = sorted(c["course_id"] for c in store.table("courses") for _ in range(int(c["sessions_per_week"])))
    assert sorted(r["course_id"] for r in rows) == want
    assert min(meta["process_best"]) == meta["final_cost"]


def test_checker_and_engine_agree_on_a_bad_timetable():
    rows, meta = run_engine("department", 1, iterations=1, seed=3)
    store = Store(os.path.join(BASE, "data", "samples", "department"))
    clashes, warnings = check(rows, store.tables(), store.rules())
    assert len(clashes) == meta["hard_clashes"] > 0
    assert sum(w["points"] for w in warnings) == meta["soft_cost"] > 0


@pytest.mark.parametrize("sample", ["small", "department"])
def test_one_mpi_process_equals_serial_version(tmp_path, sample):
    serial = os.path.join(BASE, "engine", "serial_engine" + (".exe" if os.name == "nt" else ""))
    data = os.path.join(BASE, "data", "samples", sample)
    # Few iterations, so that the search does not stop early on a perfect timetable.
    subprocess.run([serial, "--data", data, "--out", str(tmp_path), "--iterations", "20000", "--seed", "9"], check=True)
    rows, meta = run_engine(sample, 1, iterations=20000, seed=9)
    with open(tmp_path / "best_timetable.csv", newline="", encoding="utf-8") as f:
        serial_rows = list(csv.DictReader(f))
    if meta["final_cost"] == 0:
        assert json.load(open(tmp_path / "run_meta.json"))["final_cost"] == 0
    else:
        assert rows == serial_rows


def test_processes_share_their_best_during_the_run():
    _, meta = run_engine("department", 4, iterations=100000, exchanges=20, seed=2)
    costs = [c for _, c in meta["history"]]
    assert meta["exchanges"] == 20 and meta["adopted"] > 0
    assert costs == sorted(costs, reverse=True)


def test_same_seed_gives_same_timetable():
    a, b = (run_engine("department", 3, iterations=50000, seed=4)[0] for _ in range(2))
    assert a == b


def test_time_limit():
    _, meta = run_engine("department", 2, time_limit=1, seed=1)
    assert meta["elapsed_seconds"] < 2


def test_extra_workers_or_clear_warning():
    rows, meta = run_engine("department", 2, time_limit=1, spawn=2, seed=1)
    assert len(rows) == 216
    assert meta["processes"] == 4 if meta["spawned"] else meta["warnings"]


# ---------- Data entry ----------
def test_add_edit_delete(client):
    row = {"course_id": "IT401", "course_name": 'Data, Mining & "AI" <b>', "teacher_id": "T01", "section_id": "BSIT-7C",
           "requires_lab": "0", "sessions_per_week": "2", "preferred_slots": "Mon1;Mon2"}
    r = client.post("/api/data/courses", json={"row": row}).json
    assert r["ok"] and r["tables"]["courses"][-1] == row
    result = generate(client)["timetable"]
    mine = [x for x in result["rows"] if x["course_id"] == "IT401"]
    assert len(mine) == 2 and mine[0]["course_name"] == row["course_name"]  # a comma no longer loses the course
    assert client.get("/export/pdf?view=section").data[:5] == b"%PDF-"
    r = client.post("/api/data/courses", json={"row": {**row, "sessions_per_week": 3}, "original_id": "IT401"}).json
    assert r["tables"]["courses"][-1]["sessions_per_week"] == "3" and r["timetable"]["outdated"]
    assert client.post("/api/data/courses/delete", json={"id": "IT401"}).json["ok"]


@pytest.mark.parametrize("table,row,part", [
    ("courses", {"course_id": "IT301"}, "used twice"), ("courses", {"course_id": ""}, "required"),
    ("courses", {"sessions_per_week": "abc"}, "whole number"), ("courses", {"sessions_per_week": "0"}, "whole number"),
    ("courses", {"teacher_id": "T99"}, "does not exist"), ("courses", {"preferred_slots": "Sun1"}, "Unknown preferred slot"),
    ("rooms", {"room_id": "X", "room_name": "X", "is_lab": "0", "capacity": "-5"}, "whole number"),
    ("teachers", {"teacher_id": "t01", "teacher_name": "X", "max_per_day": "4"}, "used twice"),
])
def test_bad_rows_are_refused(client, table, row, part):
    base = {"course_id": "N1", "course_name": "New", "teacher_id": "T01", "section_id": "BSIT-7A",
            "requires_lab": "0", "sessions_per_week": "2"} if table == "courses" else {}
    before = client.get("/api/state").json["tables"]
    r = client.post(f"/api/data/{table}", json={"row": {**base, **row}})
    assert r.status_code == 400 and part in r.json["error"]
    assert client.get("/api/state").json["tables"] == before


def test_teacher_in_use_cannot_be_deleted(client):
    assert "Still used" in client.post("/api/data/teachers/delete", json={"id": "T01"}).json["error"]


def test_import_and_export(client):
    data = client.get("/api/data/rooms/export").data
    good = client.post("/api/data/rooms/import", data={"file": (io.BytesIO(data + b"R9,\"Hall, A\",0,90\n"), "r.csv")}).json
    assert good["count"] == 5 and good["tables"]["rooms"][-1]["room_name"] == "Hall, A"
    for bad in (b"a,b\n1,2\n", b"room_id,room_name,is_lab,capacity\nR1,A,0,x\n", b"\xff\xfe\x00", b""):
        assert client.post("/api/data/rooms/import", data={"file": (io.BytesIO(bad), "r.csv")}).status_code == 400
    assert len(client.get("/api/state").json["tables"]["rooms"]) == 5


def test_rules(client):
    rules = client.get("/api/state").json["rules"]
    assert client.post("/api/rules", json={**rules, "student_gap": 0}).json["rules"]["student_gap"] == 0
    assert client.post("/api/rules", json={**rules, "student_gap": 99}).status_code == 400


# ---------- Generate ----------
def test_impossible_data_is_explained(client):
    for room in ("LAB1", "LAB2"):
        client.post("/api/data/rooms/delete", json={"id": room})
    r = generate(client)
    assert not r["ok"] and "no lab has space" in r["error"]


@pytest.mark.parametrize("change", [{"processes": 0}, {"processes": "x"}, {"iterations": 5}, {"exchanges": -1}, {"extra_workers": 99}])
def test_bad_generate_settings(client, change):
    assert not generate(client, **change)["ok"]


def test_failed_run_keeps_the_old_timetable(client, monkeypatch):
    before = generate(client)["timetable"]["rows"]
    monkeypatch.setattr(engine_runner, "engine_path", lambda: "/missing/engine")
    r = generate(client)
    assert "not compiled" in r["error"]
    assert client.get("/api/state").json["timetable"]["rows"] == before


# ---------- Manual adjustment ----------
def test_move_undo_and_clash_report(client):
    rows = generate(client)["timetable"]["rows"]
    a = rows[0]
    b = next(r for r in rows if r["teacher_id"] == a["teacher_id"] and (r["day"], r["slot_time"]) != (a["day"], a["slot_time"]))
    r = client.post("/api/move", json={"session_id": a["session_id"], "day": b["day"], "slot_time": b["slot_time"]}).json
    assert len(r["timetable"]["rows"]) == len(rows)  # moving a class never loses classes
    assert any(c["type"] == "Teacher" for c in r["timetable"]["report"]["clashes"])
    r = client.post("/api/undo", json={}).json
    assert r["timetable"]["rows"] == rows and r["timetable"]["report"]["clashes"] == []


def test_lab_in_normal_room_is_reported(client):
    lab = next(r for r in generate(client)["timetable"]["rows"] if r["is_lab_course"] == "1")
    r = client.post("/api/move", json={"session_id": lab["session_id"], "day": lab["day"], "slot_time": lab["slot_time"], "room_id": "R101"}).json
    assert any(c["type"] == "Lab" for c in r["timetable"]["report"]["clashes"])


def test_many_random_moves_keep_every_class(client):
    rows = generate(client)["timetable"]["rows"]
    rnd = random.Random(1)
    for _ in range(100):
        s = rnd.choice(rows)["session_id"]
        assert client.post("/api/move", json={"session_id": s, "day": rnd.choice(DAYS), "slot_time": rnd.choice(TIMES)}).json["ok"]
    now = client.get("/api/state").json["timetable"]["rows"]
    assert sorted(r["session_id"] for r in now) == sorted(r["session_id"] for r in rows)


def test_bad_moves(client):
    generate(client)
    for bad in ({"session_id": "1", "day": "Sun", "slot_time": TIMES[0]}, {"session_id": "999", "day": "Mon", "slot_time": TIMES[0]},
                {"session_id": "1", "day": "Mon", "slot_time": TIMES[0], "room_id": "nope"}, {}):
        assert client.post("/api/move", json=bad).status_code == 400


# ---------- Export and pages ----------
def test_exports(client):
    assert client.get("/export/csv").status_code == 404 and client.get("/export/pdf").status_code == 404
    rows = generate(client)["timetable"]["rows"]
    assert list(csv.DictReader(io.StringIO(client.get("/export/csv").text))) == rows
    for view, pages in (("section", 3), ("teacher", 5), ("room", len({r["room_id"] for r in rows}))):
        pdf = client.get(f"/export/pdf?view={view}").data
        assert pdf.count(b"/Type /Page\n") == pages
    assert client.get("/export/pdf?view=section&id=BSIT-7A").status_code == 200
    assert client.get("/export/pdf?view=section&id=none").status_code == 404


def test_pages_and_other_site(client):
    assert client.get("/").status_code == 200
    assert client.get("/nothing").status_code == 404
    assert client.post("/api/undo", json={}, headers={"Origin": "http://evil.example"}).status_code == 403
    for name in ("small", "department"):
        assert client.post("/api/sample", json={"name": name}).json["ok"]
    assert client.post("/api/sample", json={"name": "../x"}).status_code == 400

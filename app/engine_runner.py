"""Starts the C++ MPI engine as a separate process and reads its result."""
import json
import os
import shutil
import subprocess
import tempfile

from storage import DataError, read_csv

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
WINDOWS = os.name == "nt"


def engine_path():
    name = "timetable_engine.exe" if WINDOWS else "timetable_engine"
    return os.path.join(BASE_DIR, "engine", name)


def find_mpiexec():
    """Microsoft MPI on Windows; the mpiexec on the PATH on Linux."""
    if WINDOWS:
        for folder in (os.environ.get("MSMPI_BIN"), r"C:\Program Files\Microsoft MPI\Bin"):
            path = os.path.join(folder, "mpiexec.exe") if folder else ""
            if path and os.path.exists(path):
                return path
    return shutil.which("mpiexec")


def command(processes, options):
    mpiexec, engine = find_mpiexec(), engine_path()
    if not mpiexec:
        raise DataError("MPI is not installed (mpiexec was not found). See the user manual, section 1.")
    if not os.path.exists(engine):
        raise DataError("The engine is not compiled yet. Run build_windows.bat (Windows) or make (Linux) in the engine folder.")
    cmd = [mpiexec]
    if not WINDOWS:
        version = subprocess.run([mpiexec, "--version"], capture_output=True, text=True).stdout
        if "Open MPI" in version or "OpenRTE" in version:
            cmd.append("--oversubscribe")  # allow more processes than CPU cores
    cmd += ["-n", str(processes), engine]
    for name, value in options.items():
        cmd += ["--" + name, str(value)]
    return cmd


def run(data_dir, processes, timeout, **options):
    """Runs the engine and returns (timetable rows, statistics). Raises DataError if it fails."""
    options = {k.replace("_", "-"): v for k, v in options.items()}
    with tempfile.TemporaryDirectory() as out:
        cmd = command(processes, {"data": data_dir, "out": out, **options})
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout, cwd=BASE_DIR)
        except subprocess.TimeoutExpired:
            raise DataError("The engine took too long and was stopped. Use fewer iterations or a shorter time.")
        except OSError as e:
            raise DataError(f"The engine could not be started: {e}")
        result, meta = os.path.join(out, "best_timetable.csv"), os.path.join(out, "run_meta.json")
        if p.returncode != 0 or not os.path.exists(result) or not os.path.exists(meta):
            lines = [x for x in (p.stderr + "\n" + p.stdout).splitlines() if x.strip()]
            own = [x for x in lines if x.startswith("ERROR:")]
            raise DataError("The engine failed. " + (own or lines or [f"Exit code {p.returncode}"])[0])
        with open(meta, encoding="utf-8") as f:
            info = json.load(f)
        info["warnings"] = [x[9:] for x in p.stderr.splitlines() if x.startswith("WARNING: ")]
        return read_csv(result), info

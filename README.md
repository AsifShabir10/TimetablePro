# TimetablePro: parallel university timetable generator

Group 8: Muhammad Asif (ITF11251) and Arshmah Zafar (ITF11246)
Course: Parallel and Distributed Computing

TimetablePro builds clash-free class timetables for a department. A C++ MPI engine searches for
the timetable and a Flask web page is used to enter data, view, adjust and export it.

## Start on Windows
1. Install Python 3.10 or newer (tick "Add to PATH") and Microsoft MPI (`msmpisetup.exe`).
2. Double-click `run_windows.bat`. The page opens at http://127.0.0.1:5000.

To compile the engine yourself, install MSYS2 g++ and the MPI SDK (`msmpisdk.msi`), then run `engine\build_windows.bat`.

## Start on Linux
    sudo apt install g++ make openmpi-bin libopenmpi-dev
    make -C engine
    pip install -r requirements.txt
    python app/app.py

## Run only the engine (from the project folder)
    mpiexec -n 4 engine/timetable_engine --data data --out output --time-limit 3

| Option | Meaning |
|---|---|
| `--iterations N` | iterations of every process (default 200000) |
| `--total-iterations N` | iterations divided between the processes |
| `--time-limit S` | run for S seconds instead |
| `--exchanges N` | how often the best timetable is shared (default 50, 0 = only at the end) |
| `--spawn N` | add N workers during the run (MPI_Comm_spawn) |
| `--seed N` | the same seed and iterations give the same timetable |

## Tests and benchmark
    cd engine && make test_engine && ./test_engine ../data/samples/department && cd ..
    python -m pytest tests -v
    python tools/benchmark.py

## Folders
| Folder | Content |
|---|---|
| `engine` | `model.hpp` data and CSV, `annealer.hpp` cost function and search, `output.hpp` options and result files, `timetable_engine.cpp` MPI engine, `serial_engine.cpp` serial prototype, `test_engine.cpp` unit tests |
| `app` | `app.py` web server, `storage.py` data entry, `checker.py` clash report, `engine_runner.py` starts MPI, `pdf_export.py` PDF |
| `data` | the current data (CSV) and two samples |
| `tests`, `tools` | integration tests, benchmark, dataset generator |
| `docs` | SRS and design, engine design notes, test report, user manual, final report, benchmark results |

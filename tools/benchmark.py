"""Phase 6: measures the engine and draws the graphs for the report.

    python tools/benchmark.py            full run (about 8 minutes)
    python tools/benchmark.py --quick    short run to see that everything works

Results: docs/benchmark/results.csv, summary.md and five graphs (PNG).
Experiment A (speedup): a fixed amount of work is divided between the processes.
Experiment B (quality): every run gets the same time; do more processes find a better timetable?
Experiment C (sharing): the same as B with and without sharing the best timetable during the run.
Experiment D (quality, equal work): every process does the same number of iterations. This is what
equal time gives on a computer with a free core for every process, so it can also be measured on a small PC.
"""
import argparse
import csv
import os
import platform
import statistics
import sys
import tempfile

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(BASE, "app"))
sys.path.insert(0, os.path.join(BASE, "tools"))
import engine_runner
from make_dataset import make

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

PROCESSES = [1, 2, 4, 8]
SIZES = [12, 24, 36]  # sections; every section has 18 classes a week
COLORS = ["#1d4ed8", "#c2410c", "#0f766e"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--out", default=os.path.join(BASE, "docs", "benchmark"))
    a = ap.parse_args()
    work, repeats, seconds = (400_000, 1, 0.5) if a.quick else (8_000_000, 5, 1.0)
    quality_repeats = 2 if a.quick else 10
    os.makedirs(a.out, exist_ok=True)
    log = []

    def run(folder, exp, sessions, p, seed, sharing, **options):
        _, m = engine_runner.run(folder, p, 600, seed=seed * 1000, exchanges=50 if sharing else 0, **options)
        log.append({"experiment": exp, "sessions": sessions, "processes": p, "sharing": int(sharing), "seed": seed * 1000,
                    "seconds": m["elapsed_seconds"], "comm_seconds": m["comm_seconds"], "iterations": m["iterations"],
                    "cost": m["final_cost"], "clashes": m["hard_clashes"]})
        print(exp, sessions, "sessions,", p, "processes:", f"{m['elapsed_seconds']:.2f}s, cost {m['final_cost']:.0f}", flush=True)

    with tempfile.TemporaryDirectory() as tmp:
        data = []
        for s in SIZES:
            folder = os.path.join(tmp, str(s))
            data.append((make(folder, s), folder))
        run(data[0][1], "warmup", data[0][0], 1, 1, True, total_iterations=100_000)
        for n, folder in data:
            for seed in range(1, repeats + 1):
                for p in PROCESSES:
                    run(folder, "A", n, p, seed, True, total_iterations=work)
        for n, folder in data:
            for seed in range(1, quality_repeats + 1):
                for p in PROCESSES:
                    run(folder, "B", n, p, seed, True, time_limit=seconds)
        for n, folder in data:
            for seed in range(1, quality_repeats + 1):
                for p in PROCESSES:
                    run(folder, "D", n, p, seed, True, iterations=work // 8)
        n, folder = data[-1]
        for seed in range(1, quality_repeats + 1):
            for p in PROCESSES[1:]:
                run(folder, "C", n, p, seed, False, time_limit=seconds)

    log = [r for r in log if r["experiment"] != "warmup"]
    with open(os.path.join(a.out, "results.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=log[0], lineterminator="\n")
        w.writeheader()
        w.writerows(log)

    def pick(exp, n, p, field):
        return [r[field] for r in log if (r["experiment"], r["sessions"], r["processes"]) == (exp, n, p)]

    med = statistics.median
    sizes, cpus = [n for n, _ in data], os.cpu_count()
    times = {n: [med(pick("A", n, p, "seconds")) for p in PROCESSES] for n in sizes}
    comm = {n: [med(pick("A", n, p, "comm_seconds")) for p in PROCESSES] for n in sizes}
    cost = {n: [statistics.mean(pick("B", n, p, "cost")) for p in PROCESSES] for n in sizes}
    equal = {n: [statistics.mean(pick("D", n, p, "cost")) for p in PROCESSES] for n in sizes}
    alone = [cost[sizes[-1]][0]] + [statistics.mean(pick("C", sizes[-1], p, "cost")) for p in PROCESSES[1:]]
    speed = {n: [t[0] / x for x in t] for n, t in times.items()}

    md = [f"Computer: {platform.system()} {platform.machine()}, {cpus} logical CPUs. "
          f"A: {work:,} iterations in total, median of {repeats} runs. B and C: {seconds} s, mean of {quality_repeats} runs.", "",
          "## A. Fixed work divided between the processes", "",
          "| Sessions | Processes | Time (s) | Speedup | Efficiency | Communication and waiting (s) |", "|---|---|---|---|---|---|"]
    for n in sizes:
        md += [f"| {n} | {p} | {times[n][i]:.2f} | {speed[n][i]:.2f} | {speed[n][i] / p:.0%} | {comm[n][i]:.2f} |" for i, p in enumerate(PROCESSES)]
    md += ["", "## B. Average final cost in the same time (lower is better)", "",
           "| Sessions | " + " | ".join(f"{p} proc." for p in PROCESSES) + " |", "|---" * 5 + "|"]
    md += [f"| {n} | " + " | ".join(f"{c:.1f}" for c in cost[n]) + " |" for n in sizes]
    md += ["", f"## C. Sharing during the run or only at the end ({sizes[-1]} sessions)", "",
           "| | " + " | ".join(f"{p} proc." for p in PROCESSES) + " |", "|---" * 5 + "|",
           "| Sharing 50 times | " + " | ".join(f"{c:.1f}" for c in cost[sizes[-1]]) + " |",
           "| Only at the end | " + " | ".join(f"{c:.1f}" for c in alone) + " |", "",
           f"## D. Average final cost with equal work per process ({work // 8:,} iterations each)", "",
           "| Sessions | " + " | ".join(f"{p} proc." for p in PROCESSES) + " |", "|---" * 5 + "|"]
    md += [f"| {n} | " + " | ".join(f"{c:.1f}" for c in equal[n]) + " |" for n in sizes] + [""]
    with open(os.path.join(a.out, "summary.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md))

    plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False})

    def graph(name, ylabel, series, ideal=None):
        fig, ax = plt.subplots(figsize=(6.4, 3.7), dpi=160)
        if ideal:
            ax.plot(PROCESSES, ideal, "--", color="#64748b", label="Ideal")
        for (label, ys), color, mark in zip(series, COLORS, "os^"):
            ax.plot(PROCESSES, ys, marker=mark, color=color, linewidth=2, label=label)
        ax.set_xscale("log", base=2)
        ax.set_xticks(PROCESSES, PROCESSES)
        ax.minorticks_off()
        ax.set_ylim(bottom=0)
        ax.set_xlabel("MPI processes")
        ax.set_ylabel(ylabel)
        ax.grid(axis="y", color="#e2e8f0")
        ax.legend(frameon=False)
        fig.tight_layout()
        fig.savefig(os.path.join(a.out, name))
        plt.close(fig)

    label = "{} classes".format
    graph("speedup.png", "Speedup", [(label(n), speed[n]) for n in sizes], PROCESSES)
    graph("efficiency.png", "Efficiency (%)", [(label(n), [100 * s / p for s, p in zip(speed[n], PROCESSES)]) for n in sizes], [100] * 4)
    graph("quality.png", f"Average cost after {seconds:g} s", [(label(n), cost[n]) for n in sizes])
    graph("equal_work.png", "Average final cost", [(label(n), equal[n]) for n in sizes])
    graph("sharing.png", f"Average cost after {seconds:g} s", [("Sharing 50 times", cost[sizes[-1]]), ("Only at the end", alone)])
    print("\nSaved in", a.out)


if __name__ == "__main__":
    main()

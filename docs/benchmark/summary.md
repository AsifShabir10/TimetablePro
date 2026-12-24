Computer: Linux x86_64, 2 logical CPUs. A: 8,000,000 iterations in total, median of 5 runs. B and C: 1.0 s, mean of 10 runs.

## A. Fixed work divided between the processes

| Sessions | Processes | Time (s) | Speedup | Efficiency | Communication and waiting (s) |
|---|---|---|---|---|---|
| 216 | 1 | 2.91 | 1.00 | 100% | 0.00 |
| 216 | 2 | 1.72 | 1.70 | 85% | 0.01 |
| 216 | 4 | 1.59 | 1.83 | 46% | 0.23 |
| 216 | 8 | 1.74 | 1.67 | 21% | 0.56 |
| 432 | 1 | 2.96 | 1.00 | 100% | 0.00 |
| 432 | 2 | 1.70 | 1.74 | 87% | 0.14 |
| 432 | 4 | 1.84 | 1.61 | 40% | 0.27 |
| 432 | 8 | 1.83 | 1.62 | 20% | 0.52 |
| 648 | 1 | 3.05 | 1.00 | 100% | 0.00 |
| 648 | 2 | 1.81 | 1.68 | 84% | 0.49 |
| 648 | 4 | 1.75 | 1.75 | 44% | 0.34 |
| 648 | 8 | 1.87 | 1.63 | 20% | 0.61 |

## B. Average final cost in the same time (lower is better)

| Sessions | 1 proc. | 2 proc. | 4 proc. | 8 proc. |
|---|---|---|---|---|
| 216 | 5.6 | 4.0 | 3.9 | 4.8 |
| 432 | 20.1 | 17.0 | 20.7 | 23.9 |
| 648 | 45.0 | 40.7 | 64.0 | 72.0 |

## C. Sharing during the run or only at the end (648 sessions)

| | 1 proc. | 2 proc. | 4 proc. | 8 proc. |
|---|---|---|---|---|
| Sharing 50 times | 45.0 | 40.7 | 64.0 | 72.0 |
| Only at the end | 45.0 | 41.0 | 72.4 | 140.7 |

## D. Average final cost with equal work per process (1,000,000 iterations each)

| Sessions | 1 proc. | 2 proc. | 4 proc. | 8 proc. |
|---|---|---|---|---|
| 216 | 7.8 | 6.4 | 4.0 | 4.4 |
| 432 | 44.1 | 28.2 | 25.4 | 21.2 |
| 648 | 113.1 | 92.6 | 74.6 | 63.7 |

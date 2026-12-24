// serial_engine.cpp - Phase 2: the single-threaded prototype (no MPI needed).
// With the same seed it gives exactly the same timetable as the MPI engine on 1 process.
#include <iostream>
#include "output.hpp"

int main(int argc, char** argv) {
    try {
        Options o = parseOptions(argc, argv);
        Problem p = parseProblem(readInputFiles(o.dataDir));
        auto start = std::chrono::steady_clock::now();
        auto elapsed = [&] { return std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count(); };

        Annealer search(p, o.seed);
        long long n = o.totalIterations ? o.totalIterations : o.iterations;
        if (o.timeLimit > 0) search.runUntil(o.timeLimit, o.timeLimit, elapsed);
        else search.runIterations(0, n, n);

        RunInfo info;
        info.elapsed = elapsed();
        info.iterations = search.iterationsDone();
        info.processBest = {search.bestCost()};
        info.history = {{info.elapsed, search.bestCost()}};
        saveResult(o, p, search.best(), info);
        std::cout << "[Serial] cost=" << search.bestCost() << " time=" << info.elapsed << "s\n";
    } catch (const std::exception& e) {
        std::cerr << "ERROR: " << e.what() << "\n";
        return 2;
    }
    return 0;
}

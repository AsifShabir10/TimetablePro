// timetable_engine.cpp - Phase 3: the parallel engine.
//
// 1. Rank 0 reads the input files and sends them to everyone       (MPI_Bcast)
// 2. Every process runs simulated annealing from its own random start
// 3. Many times during the search they find the best timetable so far (MPI_Allreduce + MPI_MINLOC)
//    and its owner sends it to everyone                              (MPI_Bcast)
//    Processes that are doing worse than average continue from it.
// 4. Rank 0 collects the statistics and saves the result           (MPI_Gather, MPI_Reduce)
// Extra: --spawn N adds N new workers while the program is running (MPI_Comm_spawn)
#define OMPI_SKIP_MPICXX  // we use the C functions only (avoids old Open MPI C++ warnings)
#include <mpi.h>
#include <iostream>
#include "output.hpp"

struct CostRank { double cost; int rank; };  // layout of MPI_DOUBLE_INT

static void bcastString(std::string& s, MPI_Comm comm) {
    int rank, n = static_cast<int>(s.size());
    MPI_Comm_rank(comm, &rank);
    MPI_Bcast(&n, 1, MPI_INT, 0, comm);
    if (rank != 0) s.resize(n);
    if (n > 0) MPI_Bcast(&s[0], n, MPI_CHAR, 0, comm);
}

// Everything the parallel search needs to know about its progress.
struct SearchState {
    int round = 0;           // next round to run
    double startTime = 0;    // MPI_Wtime() when the search began
    double commSeconds = 0;  // time spent in communication, including waiting
    int adopted = 0;         // how often this process continued from the shared best
    double globalBest = 1e300;
    Solution globalSolution;
};

// All processes learn the best timetable found by any of them.
static void shareBest(Annealer& search, SearchState& st, MPI_Comm comm, bool adopt) {
    double t0 = MPI_Wtime();
    int rank, size;
    MPI_Comm_rank(comm, &rank);
    MPI_Comm_size(comm, &size);

    CostRank mine{search.bestCost(), rank}, winner{0, 0};
    MPI_Allreduce(&mine, &winner, 1, MPI_DOUBLE_INT, MPI_MINLOC, comm);

    if (winner.cost < st.globalBest) {  // send it only when it is an improvement
        st.globalBest = winner.cost;
        st.globalSolution = search.best();  // right size everywhere; the winner's is the real one
        MPI_Bcast(st.globalSolution.data(), static_cast<int>(st.globalSolution.size() * 2), MPI_INT, winner.rank, comm);
    }
    if (adopt && size > 1) {
        double current = search.currentCost(), sum = 0;
        MPI_Allreduce(&current, &sum, 1, MPI_DOUBLE, MPI_SUM, comm);
        if (current > sum / size) {  // worse than average: continue from the best one
            search.restartFrom(st.globalSolution);
            ++st.adopted;
        }
    }
    st.commSeconds += MPI_Wtime() - t0;
}

// Starts new worker processes and joins them with the old ones in one communicator.
static MPI_Comm addWorkers(int count, char* program, MPI_Comm comm, MPI_Comm& children) {
    MPI_Comm merged = comm;
    std::vector<int> errors(count, MPI_SUCCESS);
    MPI_Comm_set_errhandler(comm, MPI_ERRORS_RETURN);
    int rc = MPI_Comm_spawn(program, MPI_ARGV_NULL, count, MPI_INFO_NULL, 0, comm, &children, errors.data());
    MPI_Comm_set_errhandler(comm, MPI_ERRORS_ARE_FATAL);
    if (rc != MPI_SUCCESS || children == MPI_COMM_NULL) return comm;  // carry on without them
    MPI_Intercomm_merge(children, 0, &merged);  // old processes keep the lowest ranks
    return merged;
}

// New workers receive the input, the options and the current state from rank 0.
static void syncState(InputText& in, Options& o, SearchState& st, int sessions, MPI_Comm comm) {
    for (auto& f : in.file) bcastString(f, comm);
    double numbers[7] = {(double)o.iterations, o.timeLimit, (double)o.exchanges, (double)o.seed,
                         (double)st.round, MPI_Wtime() - st.startTime, st.globalBest};
    MPI_Bcast(numbers, 7, MPI_DOUBLE, 0, comm);
    MPI_Bcast(&sessions, 1, MPI_INT, 0, comm);
    o.iterations = (long long)numbers[0]; o.timeLimit = numbers[1]; o.exchanges = (int)numbers[2];
    o.seed = (unsigned long long)numbers[3]; st.round = (int)numbers[4]; st.globalBest = numbers[6];
    st.startTime = MPI_Wtime() - numbers[5];
    st.globalSolution.resize(sessions);
    MPI_Bcast(st.globalSolution.data(), sessions * 2, MPI_INT, 0, comm);
}

int main(int argc, char** argv) {
    MPI_Init(&argc, &argv);
    MPI_Comm parent, comm = MPI_COMM_WORLD;
    MPI_Comm_get_parent(&parent);
    const bool isNewWorker = parent != MPI_COMM_NULL;
    if (isNewWorker) MPI_Intercomm_merge(parent, 1, &comm);
    MPI_Comm link = parent;  // connection between the old processes and the new workers

    int rank, size;
    MPI_Comm_rank(comm, &rank);
    MPI_Comm_size(comm, &size);

    Options o;
    InputText input;
    SearchState st;
    std::string error;

    if (isNewWorker) {
        syncState(input, o, st, 0, comm);
    } else {
        if (rank == 0) {
            try { o = parseOptions(argc, argv); input = readInputFiles(o.dataDir); }
            catch (const std::exception& e) { error = e.what(); }
        } else {
            try { o = parseOptions(argc, argv); } catch (const std::exception&) {}
        }
        bcastString(error, comm);
        if (error.empty()) for (auto& f : input.file) bcastString(f, comm);
    }

    Problem problem;
    if (error.empty()) {
        // Every process parses the same text, so all of them find the same error, if any.
        try { problem = parseProblem(input); } catch (const std::exception& e) { error = e.what(); }
    }
    if (!error.empty()) {
        if (rank == 0) std::cerr << "ERROR: " << error << std::endl;
        MPI_Finalize();
        return 2;
    }

    if (!isNewWorker && o.totalIterations > 0) o.iterations = std::max(1LL, o.totalIterations / size);
    Annealer search(problem, o.seed + 7919ULL * rank);  // a different start for every process
    if (isNewWorker) search.restartFrom(st.globalSolution);

    const int rounds = std::max(1, o.exchanges);
    int spawned = 0;
    RunInfo info;
    if (!isNewWorker) {
        MPI_Barrier(comm);
        st.startTime = MPI_Wtime();
    }
    auto elapsed = [&] { return MPI_Wtime() - st.startTime; };

    while (st.round < rounds) {
        // --- compute: one part of the search, without any communication
        const int r = st.round;
        if (o.timeLimit > 0) search.runUntil(o.timeLimit * (r + 1) / rounds, o.timeLimit, elapsed);
        else search.runIterations(o.iterations * r / rounds, o.iterations * (r + 1) / rounds, o.iterations);

        // --- communicate
        ++st.round;
        shareBest(search, st, comm, st.round < rounds);
        if (rank == 0) info.history.push_back({elapsed(), st.globalBest});
        if (st.globalBest == 0) break;  // perfect timetable: nothing left to improve

        if (!isNewWorker && o.spawn > 0 && spawned == 0 && st.round == std::max(1, rounds / 4) && st.round < rounds) {
            MPI_Comm bigger = addWorkers(o.spawn, argv[0], comm, link);
            if (bigger != comm) {
                comm = bigger;
                spawned = o.spawn;
                syncState(input, o, st, (int)problem.sessionCourse.size(), comm);
            } else {
                o.spawn = 0;
                if (rank == 0) std::cerr << "WARNING: extra workers could not be started" << std::endl;
            }
        }
    }

    // --- statistics
    info.elapsed = elapsed();
    MPI_Comm_size(comm, &size);
    info.processes = size;
    info.spawned = spawned;
    info.exchanges = o.exchanges == 0 ? 0 : st.round;
    if (rank == 0) info.processBest.resize(size);
    double mine = search.bestCost();
    long long done = search.iterationsDone();
    MPI_Gather(&mine, 1, MPI_DOUBLE, info.processBest.data(), 1, MPI_DOUBLE, 0, comm);
    MPI_Reduce(&done, &info.iterations, 1, MPI_LONG_LONG, MPI_SUM, 0, comm);
    MPI_Reduce(&st.adopted, &info.adopted, 1, MPI_INT, MPI_SUM, 0, comm);
    MPI_Reduce(&st.commSeconds, &info.commSeconds, 1, MPI_DOUBLE, MPI_MAX, 0, comm);

    int status = 0;
    if (rank == 0) {
        try {
            saveResult(o, problem, st.globalSolution, info);
            std::cout << "[TimetablePro] processes=" << size << " cost=" << st.globalBest
                      << " time=" << info.elapsed << "s" << std::endl;
        } catch (const std::exception& e) {
            std::cerr << "ERROR: " << e.what() << std::endl;
            status = 2;
        }
    }
    if (link != MPI_COMM_NULL) {  // separate the two groups cleanly before the end
        MPI_Barrier(comm);
        MPI_Comm_free(&comm);
        MPI_Comm_disconnect(&link);
    }
    MPI_Finalize();
    return status;
}

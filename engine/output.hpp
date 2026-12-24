// output.hpp - command line options and result files, shared by both programs.
#pragma once
#include <fstream>
#include <iomanip>
#include "annealer.hpp"

struct Options {
    std::string dataDir = "data", outDir = "output";
    long long iterations = 200000;   // per process
    long long totalIterations = 0;   // if set: this total is divided between the processes
    double timeLimit = 0;            // if set: run for this many seconds instead
    int exchanges = 50;              // how many times the processes share their best timetable
    int spawn = 0;                   // extra workers added at run time (MPI_Comm_spawn)
    unsigned long long seed = 1;
};

inline Options parseOptions(int argc, char** argv) {
    Options o;
    for (int i = 1; i < argc; i += 2) {
        std::string k = argv[i];
        if (i + 1 >= argc) throw std::runtime_error("missing value after " + k);
        std::string v = argv[i + 1];
        try {
            if (k == "--data") o.dataDir = v;
            else if (k == "--out") o.outDir = v;
            else if (k == "--iterations") o.iterations = std::stoll(v);
            else if (k == "--total-iterations") o.totalIterations = std::stoll(v);
            else if (k == "--time-limit") o.timeLimit = std::stod(v);
            else if (k == "--exchanges") o.exchanges = std::stoi(v);
            else if (k == "--spawn") o.spawn = std::stoi(v);
            else if (k == "--seed") o.seed = std::stoull(v);
            else throw std::invalid_argument("name");
        } catch (const std::logic_error&) {
            throw std::runtime_error("bad option: " + k + " " + v);
        }
    }
    if (o.iterations < 1 || o.totalIterations < 0 || o.timeLimit < 0 || o.exchanges < 0 || o.spawn < 0 || o.spawn > 16)
        throw std::runtime_error("an option is out of range");
    return o;
}

struct RunInfo {
    int processes = 1, spawned = 0, exchanges = 0, adopted = 0;
    long long iterations = 0;
    double elapsed = 0, commSeconds = 0;
    std::vector<double> processBest;
    std::vector<std::pair<double, double>> history;  // (seconds, best cost so far)
};

inline std::string csvField(const std::string& s) {
    if (s.find_first_of(",\"") == std::string::npos) return s;
    std::string q = "\"";
    for (char c : s) { if (c == '"') q += '"'; q += c; }
    return q + "\"";
}

inline void saveResult(const Options& o, const Problem& p, const Solution& s, const RunInfo& info) {
    std::ofstream out(o.outDir + "/best_timetable.csv", std::ios::binary);
    if (!out) throw std::runtime_error("cannot write to folder " + o.outDir);
    out << "session_id,day,slot_time,course_id,course_name,teacher_id,section_id,room_id,room_name,is_lab_course,is_lab_room\n";
    for (int i = 0; i < (int)s.size(); ++i) {
        const Course& c = p.courses[p.sessionCourse[i]];
        const Room& r = p.rooms[s[i].room];
        out << i + 1 << ',' << DAY_NAMES[s[i].slot / SLOTS_PER_DAY] << ',' << SLOT_TIMES[s[i].slot % SLOTS_PER_DAY] << ','
            << csvField(c.id) << ',' << csvField(c.name) << ',' << csvField(p.teachers[c.teacher].id) << ','
            << csvField(p.sections[c.section].id) << ',' << csvField(r.id) << ',' << csvField(r.name) << ','
            << (c.needsLab ? 1 : 0) << ',' << (r.isLab ? 1 : 0) << '\n';
    }

    Timetable check(p);  // count everything again from zero before reporting it
    check.load(s);
    std::ofstream m(o.outDir + "/run_meta.json", std::ios::binary);
    m << std::fixed << std::setprecision(4) << "{\n  \"processes\": " << info.processes
      << ",\n  \"spawned\": " << info.spawned << ",\n  \"final_cost\": " << check.cost()
      << ",\n  \"hard_clashes\": " << check.hard() << ",\n  \"soft_cost\": " << check.soft()
      << ",\n  \"elapsed_seconds\": " << info.elapsed << ",\n  \"comm_seconds\": " << info.commSeconds
      << ",\n  \"iterations\": " << info.iterations << ",\n  \"exchanges\": " << info.exchanges
      << ",\n  \"adopted\": " << info.adopted << ",\n  \"seed\": " << o.seed
      << ",\n  \"total_sessions\": " << s.size() << ",\n  \"process_best\": [";
    for (size_t i = 0; i < info.processBest.size(); ++i) m << (i ? ", " : "") << info.processBest[i];
    m << "],\n  \"history\": [";
    for (size_t i = 0; i < info.history.size(); ++i)
        m << (i ? ", " : "") << '[' << info.history[i].first << ", " << info.history[i].second << ']';
    m << "]\n}\n";
    if (!out.flush() || !m.flush()) throw std::runtime_error("could not finish writing the result files");
}

// test_engine.cpp - unit tests of the data reader, the cost function and the search.
#include <iostream>
#include "annealer.hpp"

static int passed = 0, failed = 0;
static void check(bool ok, const std::string& name) {
    ok ? ++passed : ++failed;
    std::cout << (ok ? "PASS  " : "FAIL  ") << name << "\n";
}
template <class F> static bool fails(F f, const std::string& part) {
    try { f(); } catch (const std::exception& e) { return std::string(e.what()).find(part) != std::string::npos; }
    return false;
}

static InputText sample() {
    InputText in;
    in.file[0] = "course_id,course_name,teacher_id,section_id,requires_lab,sessions_per_week,preferred_slots\n"
                 "A,Course A,T1,S1,0,2,\nB,Course B,T1,S2,0,1,Mon1\nL,Lab course,T2,S1,1,1,\n";
    in.file[1] = "teacher_id,teacher_name,max_per_day,preferred_slots\nT1,One,1,\nT2,Two,4,Tue\n";
    in.file[2] = "section_id,section_name,students\nS1,S1,40\nS2,S2,60\n";
    in.file[3] = "room_id,room_name,is_lab,capacity\nR1,Room,0,60\nLB,Lab,1,40\n";
    in.file[4] = "rule,weight\npreferred_time,5\nstudent_gap,3\nsame_day_course,4\nteacher_overload,7\nlast_slot,1\nlab_misuse,2\n";
    return in;
}

// Slow and simple cost, written separately, to check the fast one.
static std::pair<int, int> slowCost(const Problem& p, const Solution& s) {
    int hard = 0, soft = 0, n = (int)s.size();
    for (int i = 0; i < n; ++i) {
        const Course& a = p.courses[p.sessionCourse[i]];
        for (int j = i + 1; j < n; ++j) {
            const Course& b = p.courses[p.sessionCourse[j]];
            if (s[i].slot == s[j].slot)
                hard += (a.teacher == b.teacher) + (a.section == b.section) + (s[i].room == s[j].room);
        }
        const Room& r = p.rooms[s[i].room];
        hard += (a.needsLab && !r.isLab) + (r.capacity < p.sections[a.section].students);
        auto& pref = a.preferred.empty() ? p.teachers[a.teacher].preferred : a.preferred;
        if (!pref.empty() && !pref[s[i].slot]) soft += p.rules.preferredTime;
        if (s[i].slot % SLOTS_PER_DAY == SLOTS_PER_DAY - 1) soft += p.rules.lastSlot;
        if (!a.needsLab && r.isLab) soft += p.rules.labMisuse;
    }
    for (int d = 0; d < NUM_DAYS; ++d) {
        for (int c = 0; c < (int)p.courses.size(); ++c) {
            int k = 0;
            for (int i = 0; i < n; ++i) k += p.sessionCourse[i] == c && s[i].slot / SLOTS_PER_DAY == d;
            soft += p.rules.sameDayCourse * std::max(0, k - 1);
        }
        for (int t = 0; t < (int)p.teachers.size(); ++t) {
            int k = 0;
            for (int i = 0; i < n; ++i) k += p.courses[p.sessionCourse[i]].teacher == t && s[i].slot / SLOTS_PER_DAY == d;
            soft += p.rules.teacherOverload * std::max(0, k - p.teachers[t].maxPerDay);
        }
        for (int q = 0; q < (int)p.sections.size(); ++q) {
            std::vector<int> used;
            for (int i = 0; i < n; ++i)
                if (p.courses[p.sessionCourse[i]].section == q && s[i].slot / SLOTS_PER_DAY == d) used.push_back(s[i].slot);
            std::sort(used.begin(), used.end());
            used.erase(std::unique(used.begin(), used.end()), used.end());
            if (!used.empty()) soft += p.rules.studentGap * (used.back() - used.front() + 1 - (int)used.size());
        }
    }
    return {hard, soft};
}

int main(int argc, char** argv) {
    check(splitCSV("A,\"Data, Mining\",\"say \"\"hi\"\"\"") == std::vector<std::string>({"A", "Data, Mining", "say \"hi\""}),
          "CSV: commas and quotes inside a quoted name");
    Problem p = parseProblem(sample());
    check(p.sessionCourse.size() == 4, "reader: number of sessions");
    check(p.courses[1].preferred[0] && !p.courses[1].preferred[1], "reader: preferred slot Mon1");
    check(p.teachers[1].preferred[6] && p.teachers[1].preferred[11] && !p.teachers[1].preferred[12], "reader: a whole preferred day");
    check(p.suitableRooms[2] == std::vector<int>({1}), "reader: a lab course may only use the lab");
    check(p.suitableRooms[1] == std::vector<int>({0}), "reader: a 60-student section does not get a 40-seat room");

    auto broken = [](int file, const std::string& from, const std::string& to) {
        return [=] { InputText in = sample(); auto& t = in.file[file]; t.replace(t.find(from), from.size(), to); parseProblem(in); };
    };
    check(fails(broken(0, "0,2,", "0,abc,"), "whole number"), "bad input: sessions = abc");
    check(fails(broken(0, "0,2,", "0,0,"), "whole number"), "bad input: sessions = 0");
    check(fails(broken(0, "T1,S1", "T9,S1"), "unknown teacher"), "bad input: unknown teacher");
    check(fails(broken(0, "B,Course", "A,Course"), "twice"), "bad input: the same course ID twice");
    check(fails(broken(0, "Mon1", "Sun1"), "unknown preferred"), "bad input: unknown preferred slot");
    check(fails([] { InputText in = sample(); in.file[0] = "course_id\n"; parseProblem(in); }, "no courses"), "bad input: no courses");

    // Sessions: 0,1 = A (T1,S1)   2 = B (T1,S2)   3 = L (T2,S1, lab)
    auto cost = [&](Solution s) { Timetable t(p); t.load(s); return std::make_pair(t.hard(), t.soft()); };
    typedef std::pair<int, int> HS;
    check(cost({{0, 6}, {0, 12}, {0, 0}, {1, 7}}) == HS(0, 0), "cost: a perfect timetable costs 0");
    check(cost({{0, 0}, {0, 12}, {0, 0}, {1, 6}}).first == 2, "cost: teacher clash + room clash");
    check(cost({{0, 6}, {0, 12}, {0, 0}, {1, 6}}).first == 1, "cost: section clash");
    check(cost({{0, 6}, {0, 12}, {0, 0}, {0, 7}}).first == 1, "cost: lab course in a normal room");
    check(cost({{0, 6}, {0, 12}, {1, 0}, {1, 7}}).first == 1, "cost: room too small");
    check(cost({{0, 6}, {0, 12}, {0, 0}, {1, 9}}) == HS(0, 6), "cost: two free hours for a section");
    check(cost({{0, 6}, {0, 7}, {0, 0}, {1, 8}}) == HS(0, 11), "cost: course twice a day (4) + teacher overload (7)");
    check(cost({{0, 6}, {0, 17}, {0, 0}, {1, 7}}) == HS(0, 1), "cost: last hour of the day");
    check(cost({{0, 6}, {0, 12}, {0, 1}, {1, 7}}) == HS(0, 5), "cost: outside the preferred time");
    check(cost({{1, 6}, {0, 12}, {0, 0}, {1, 7}}) == HS(0, 2), "cost: lecture in a lab");

    Problem big = argc > 1 ? parseProblem(readInputFiles(argv[1])) : p;
    std::mt19937 rng(5);
    Solution s(big.sessionCourse.size());
    for (auto& x : s) x = Place{(int)(rng() % big.rooms.size()), (int)(rng() % TOTAL_SLOTS)};
    Timetable t(big);
    t.load(s);
    bool same = true;
    for (int k = 0; k < 2000; ++k) {
        int i = rng() % s.size();
        s[i] = Place{(int)(rng() % big.rooms.size()), (int)(rng() % TOTAL_SLOTS)};
        t.move(i, s[i]);
        same = same && slowCost(big, s) == HS(t.hard(), t.soft());
    }
    check(same, "cost: fast update equals a full recount after each of 2000 random moves");

    Annealer a(big, 3), b(big, 3);
    a.runIterations(0, 50000, 50000);
    b.runIterations(0, 20000, 50000);
    b.runIterations(20000, 50000, 50000);
    auto again = slowCost(big, a.best());
    check(a.bestCost() == (double)again.first * big.rules.hardWeight() + again.second, "search: reported cost is the real cost");
    check(a.bestCost() == b.bestCost(), "search: same seed gives the same result");

    std::cout << passed << " passed, " << failed << " failed\n";
    return failed ? 1 : 0;
}

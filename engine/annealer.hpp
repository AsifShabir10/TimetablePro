// annealer.hpp - the cost function and the simulated annealing search (no MPI here).
#pragma once
#include <chrono>
#include <cmath>
#include <random>
#include "model.hpp"

struct Place { int room; int slot; };        // where one session (class hour) is held
typedef std::vector<Place> Solution;         // one Place for every session

// Keeps the running cost of a timetable. Small counting tables tell us at once who is busy
// in each slot, so moving one class costs a few steps instead of comparing all pairs.
class Timetable {
public:
    explicit Timetable(const Problem& prob)
        : p(prob), hardW(prob.rules.hardWeight()),
          teacherSlot(p.teachers.size() * TOTAL_SLOTS, 0), sectionSlot(p.sections.size() * TOTAL_SLOTS, 0),
          roomSlot(p.rooms.size() * TOTAL_SLOTS, 0), teacherDay(p.teachers.size() * NUM_DAYS, 0),
          courseDay(p.courses.size() * NUM_DAYS, 0) {}

    void load(const Solution& s) {
        for (int i = 0; i < (int)places.size(); ++i) change(i, -1);
        places = s;
        for (int i = 0; i < (int)places.size(); ++i) change(i, +1);
    }
    void move(int i, Place to) { change(i, -1); places[i] = to; change(i, +1); }

    int hard() const { return hardCount; }
    int soft() const { return softCost; }
    double cost() const { return static_cast<double>(hardCount) * hardW + softCost; }
    const Solution& solution() const { return places; }

private:
    const Problem& p;
    int hardW;
    Solution places;
    std::vector<int> teacherSlot, sectionSlot, roomSlot, teacherDay, courseDay;
    int hardCount = 0, softCost = 0;

    // Free hours between the first and last class of a section on one day.
    int gaps(int section, int day) const {
        const int* row = &sectionSlot[section * TOTAL_SLOTS + day * SLOTS_PER_DAY];
        int first = -1, last = -1, busy = 0;
        for (int k = 0; k < SLOTS_PER_DAY; ++k)
            if (row[k]) { if (first < 0) first = k; last = k; ++busy; }
        return busy ? last - first + 1 - busy : 0;
    }

    // Number of classes above "limit" that appear or disappear with this change.
    static int step(int& counter, int sign, int limit) {
        int before = std::max(0, counter - limit);
        counter += sign;
        return std::max(0, counter - limit) - before;
    }

    // Adds (sign=+1) or removes (sign=-1) session i and updates both costs.
    void change(int i, int sign) {
        const int ci = p.sessionCourse[i];
        const Course& c = p.courses[ci];
        const Teacher& t = p.teachers[c.teacher];
        const Room& r = p.rooms[places[i].room];
        const Rules& w = p.rules;
        const int slot = places[i].slot, day = slot / SLOTS_PER_DAY;

        // --- Hard rules: every pair of classes in the same place at the same time is one clash
        int* tables[3] = {&teacherSlot[c.teacher * TOTAL_SLOTS + slot],
                          &roomSlot[places[i].room * TOTAL_SLOTS + slot],
                          &sectionSlot[c.section * TOTAL_SLOTS + slot]};
        softCost -= w.studentGap * gaps(c.section, day);
        for (int* n : tables) {
            if (sign > 0) hardCount += (*n)++;
            else hardCount -= --(*n);
        }
        softCost += w.studentGap * gaps(c.section, day);
        if (c.needsLab && !r.isLab) hardCount += sign;
        if (r.capacity < p.sections[c.section].students) hardCount += sign;

        // --- Soft rules (preferences)
        const std::vector<char>& pref = !c.preferred.empty() ? c.preferred : t.preferred;
        if (!pref.empty() && !pref[slot]) softCost += sign * w.preferredTime;
        if (slot % SLOTS_PER_DAY == SLOTS_PER_DAY - 1) softCost += sign * w.lastSlot;
        if (!c.needsLab && r.isLab) softCost += sign * w.labMisuse;
        softCost += w.sameDayCourse * step(courseDay[ci * NUM_DAYS + day], sign, 1);
        softCost += w.teacherOverload * step(teacherDay[c.teacher * NUM_DAYS + day], sign, t.maxPerDay);
    }
};

// Simulated annealing: try a small random change; always keep it if it is better, and
// sometimes keep it if it is worse. The chance of keeping a worse one falls as it "cools".
class Annealer {
public:
    Annealer(const Problem& prob, unsigned long long seed) : p(prob), rng(seed), now(prob) {
        Solution s;
        for (int c : p.sessionCourse) s.push_back(Place{randomRoom(c), randomInt(TOTAL_SLOTS)});
        now.load(s);
        remember();
    }

    // Runs iterations [from, to) of a search that is "total" iterations long.
    void runIterations(long long from, long long to, long long total) {
        for (long long k = from; k < to; ++k) {
            if (k % 100 == 0 || k == from) setTemperature(static_cast<double>(k) / total);
            step();
        }
    }

    // Runs until elapsed() reaches "until"; the whole search lasts "total" seconds.
    template <class Clock> void runUntil(double until, double total, Clock elapsed) {
        for (double t = elapsed(); t < until; t = elapsed()) {
            setTemperature(t / total);
            for (int k = 0; k < 200; ++k) step();
        }
    }

    void restartFrom(const Solution& s) {
        now.load(s);
        if (now.cost() < bestValue) remember();
    }

    double currentCost() const { return now.cost(); }
    double bestCost() const { return bestValue; }
    const Solution& best() const { return bestPlaces; }
    long long iterationsDone() const { return done; }

private:
    const Problem& p;
    std::mt19937_64 rng;
    Timetable now;
    Solution bestPlaces;
    double bestValue = 0, temperature = 0;
    long long done = 0;

    int randomInt(int n) { return static_cast<int>(rng() % static_cast<unsigned long long>(n)); }
    double random01() { return static_cast<double>(rng() >> 11) / 9007199254740992.0; }
    int randomRoom(int course) {
        const auto& ok = p.suitableRooms[course];
        return ok[randomInt((int)ok.size())];
    }
    void remember() { bestValue = now.cost(); bestPlaces = now.solution(); }

    void setTemperature(double progress) {
        const double hot = 30.0, cold = 0.25;
        temperature = hot * std::pow(cold / hot, std::min(1.0, progress));
    }

    bool accept(double before) {
        double delta = now.cost() - before;
        return delta <= 0 || random01() < std::exp(-delta / temperature);
    }

    void step() {
        ++done;
        const int n = static_cast<int>(p.sessionCourse.size());
        const double before = now.cost();
        const int i = randomInt(n);
        const Place oldI = now.solution()[i];

        if (randomInt(4) == 0) {  // swap the times of two classes
            const int j = randomInt(n);
            const Place oldJ = now.solution()[j];
            if (i == j) return;
            now.move(i, Place{oldI.room, oldJ.slot});
            now.move(j, Place{oldJ.room, oldI.slot});
            if (!accept(before)) { now.move(j, oldJ); now.move(i, oldI); }
        } else {                  // move one class to a new time and/or room
            const int kind = randomInt(3);
            Place to = oldI;
            if (kind != 0) to.slot = randomInt(TOTAL_SLOTS);
            if (kind != 1) to.room = randomRoom(p.sessionCourse[i]);
            now.move(i, to);
            if (!accept(before)) now.move(i, oldI);
        }
        if (now.cost() < bestValue) remember();
    }
};

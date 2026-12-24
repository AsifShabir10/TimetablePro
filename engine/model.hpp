// model.hpp - the data of the problem: courses, teachers, rooms, sections, rules.
// Contains no MPI code, so the serial version, the tests and the MPI engine share it.
#pragma once
#include <algorithm>
#include <cctype>
#include <fstream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

const int NUM_DAYS = 5;
const int SLOTS_PER_DAY = 6;
const int TOTAL_SLOTS = NUM_DAYS * SLOTS_PER_DAY;  // 30 slots in a week
const char* const DAY_NAMES[NUM_DAYS] = {"Mon", "Tue", "Wed", "Thu", "Fri"};
const char* const SLOT_TIMES[SLOTS_PER_DAY] = {"08:30-09:30", "09:30-10:30", "10:30-11:30",
                                              "11:30-12:30", "13:30-14:30", "14:30-15:30"};

struct Teacher {
    std::string id, name;
    int maxPerDay = 4;
    std::vector<char> preferred;  // size 30, or empty when there is no preference
};
struct Section { std::string id, name; int students = 40; };
struct Room { std::string id, name; bool isLab = false; int capacity = 40; };
struct Course {
    std::string id, name;
    int teacher = 0, section = 0;  // positions in the teacher and section lists
    bool needsLab = false;
    int sessions = 2;
    std::vector<char> preferred;
};

// Points added to the cost when a preference (soft rule) is broken. 0 switches a rule off.
struct Rules {
    int preferredTime = 5;    // class outside the preferred times
    int studentGap = 3;       // each free hour between two classes of a section
    int sameDayCourse = 4;    // same course twice for a section on one day
    int teacherOverload = 4;  // each class above the teacher's daily maximum
    int lastSlot = 1;         // class in the last hour of the day
    int labMisuse = 1;        // normal lecture placed in a lab
    // One clash must always cost far more than a broken preference.
    int hardWeight() const {
        int m = std::max({preferredTime, studentGap, sameDayCourse, teacherOverload, lastSlot, labMisuse});
        return std::max(100, 20 * m);
    }
};

struct Problem {
    std::vector<Course> courses;
    std::vector<Teacher> teachers;
    std::vector<Section> sections;
    std::vector<Room> rooms;
    Rules rules;
    std::vector<int> sessionCourse;                // session number -> course
    std::vector<std::vector<int>> suitableRooms;   // course -> rooms it may use
};

// The five input files as plain text. Rank 0 reads them and broadcasts them.
const int NUM_FILES = 5;
const char* const FILE_NAMES[NUM_FILES] = {"courses.csv", "teachers.csv", "sections.csv", "rooms.csv", "rules.csv"};
struct InputText { std::string file[NUM_FILES]; };

inline InputText readInputFiles(const std::string& dir) {
    InputText in;
    for (int i = 0; i < NUM_FILES; ++i) {
        std::ifstream f(dir + "/" + FILE_NAMES[i], std::ios::binary);
        if (!f) throw std::runtime_error("cannot open " + dir + "/" + FILE_NAMES[i]);
        std::stringstream ss;
        ss << f.rdbuf();
        in.file[i] = ss.str();
    }
    return in;
}

inline std::string trim(const std::string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == std::string::npos) return "";
    return s.substr(a, s.find_last_not_of(" \t\r\n") - a + 1);
}

// Splits one CSV line. Text inside "quotes" may contain commas; "" means one quote.
inline std::vector<std::string> splitCSV(const std::string& line) {
    std::vector<std::string> out;
    std::string cur;
    bool quoted = false;
    for (size_t i = 0; i < line.size(); ++i) {
        char c = line[i];
        if (quoted) {
            if (c == '"' && i + 1 < line.size() && line[i + 1] == '"') { cur += '"'; ++i; }
            else if (c == '"') quoted = false;
            else cur += c;
        } else if (c == '"') quoted = true;
        else if (c == ',') { out.push_back(trim(cur)); cur.clear(); }
        else cur += c;
    }
    out.push_back(trim(cur));
    return out;
}

typedef std::map<std::string, std::string> Row;  // column name -> value

inline std::vector<Row> parseCSV(std::string text, const std::string& file) {
    if (text.compare(0, 3, "\xEF\xBB\xBF") == 0) text.erase(0, 3);  // mark added by Excel
    std::stringstream ss(text);
    std::string line;
    std::vector<std::string> header;
    std::vector<Row> rows;
    while (std::getline(ss, line)) {
        if (trim(line).empty()) continue;
        auto cols = splitCSV(line);
        if (header.empty()) { header = cols; continue; }
        if (cols.size() > header.size())
            throw std::runtime_error(file + ": too many columns in line: " + trim(line));
        Row r;
        for (size_t i = 0; i < header.size(); ++i) r[header[i]] = i < cols.size() ? cols[i] : "";
        rows.push_back(r);
    }
    return rows;
}

inline int toInt(const Row& r, const std::string& col, int def, int lo, int hi, const std::string& file) {
    auto it = r.find(col);
    if (it == r.end() || it->second.empty()) return def;
    size_t used = 0;
    int v = 0;
    try { v = std::stoi(it->second, &used); } catch (...) { used = 0; }
    if (used == 0 || used != it->second.size() || v < lo || v > hi)
        throw std::runtime_error(file + ": " + col + " must be a whole number from " + std::to_string(lo) +
                                 " to " + std::to_string(hi) + ", found '" + it->second + "'");
    return v;
}

inline std::string text(const Row& r, const std::string& col) {
    auto it = r.find(col);
    return it == r.end() ? "" : it->second;
}

inline bool isYes(std::string s) {
    for (auto& c : s) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return s == "1" || s == "true" || s == "yes";
}

// "Mon1;Mon2;Wed" means Monday slots 1 and 2 and all of Wednesday.
inline std::vector<char> parsePreferred(const std::string& s, const std::string& file) {
    std::vector<char> ok(TOTAL_SLOTS, 0);
    bool any = false;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t, ';')) {
        t = trim(t);
        if (t.empty()) continue;
        int day = -1;
        for (int d = 0; d < NUM_DAYS; ++d) if (t.compare(0, 3, DAY_NAMES[d]) == 0) day = d;
        std::string num = t.size() > 3 ? t.substr(3) : "";
        bool good = day >= 0 && (num.empty() || (num.size() == 1 && num[0] >= '1' && num[0] <= '0' + SLOTS_PER_DAY));
        if (!good) throw std::runtime_error(file + ": unknown preferred slot '" + t + "' (use Mon1 to Fri6)");
        for (int k = 0; k < SLOTS_PER_DAY; ++k)
            if (num.empty() || num[0] - '1' == k) ok[day * SLOTS_PER_DAY + k] = 1;
        any = true;
    }
    return any ? ok : std::vector<char>();
}

inline int findId(const std::map<std::string, int>& ids, const std::string& id, const std::string& what,
                  const std::string& course) {
    auto it = ids.find(id);
    if (it == ids.end()) throw std::runtime_error("courses.csv: course " + course + " uses unknown " + what + " '" + id + "'");
    return it->second;
}

inline void addId(std::map<std::string, int>& ids, const std::string& id, int pos, const std::string& file) {
    if (id.empty()) throw std::runtime_error(file + ": a row has no ID");
    if (!ids.emplace(id, pos).second) throw std::runtime_error(file + ": ID '" + id + "' appears twice");
}

inline Problem parseProblem(const InputText& in) {
    Problem p;
    std::map<std::string, int> tid, sid, rid, cid;
    for (auto& r : parseCSV(in.file[1], "teachers.csv")) {
        Teacher t;
        t.id = text(r, "teacher_id"); t.name = text(r, "teacher_name");
        t.maxPerDay = toInt(r, "max_per_day", 4, 1, SLOTS_PER_DAY, "teachers.csv");
        t.preferred = parsePreferred(text(r, "preferred_slots"), "teachers.csv");
        addId(tid, t.id, (int)p.teachers.size(), "teachers.csv");
        p.teachers.push_back(t);
    }
    for (auto& r : parseCSV(in.file[2], "sections.csv")) {
        Section s;
        s.id = text(r, "section_id"); s.name = text(r, "section_name");
        s.students = toInt(r, "students", 40, 1, 1000, "sections.csv");
        addId(sid, s.id, (int)p.sections.size(), "sections.csv");
        p.sections.push_back(s);
    }
    for (auto& r : parseCSV(in.file[3], "rooms.csv")) {
        Room m;
        m.id = text(r, "room_id"); m.name = text(r, "room_name");
        m.isLab = isYes(text(r, "is_lab"));
        m.capacity = toInt(r, "capacity", 40, 1, 1000, "rooms.csv");
        addId(rid, m.id, (int)p.rooms.size(), "rooms.csv");
        p.rooms.push_back(m);
    }
    for (auto& r : parseCSV(in.file[0], "courses.csv")) {
        Course c;
        c.id = text(r, "course_id"); c.name = text(r, "course_name");
        addId(cid, c.id, (int)p.courses.size(), "courses.csv");
        c.teacher = findId(tid, text(r, "teacher_id"), "teacher", c.id);
        c.section = findId(sid, text(r, "section_id"), "section", c.id);
        c.needsLab = isYes(text(r, "requires_lab"));
        c.sessions = toInt(r, "sessions_per_week", 2, 1, 10, "courses.csv");
        c.preferred = parsePreferred(text(r, "preferred_slots"), "courses.csv");
        p.courses.push_back(c);
    }
    for (auto& r : parseCSV(in.file[4], "rules.csv")) {
        std::string n = text(r, "rule");
        int w = toInt(r, "weight", 0, 0, 20, "rules.csv");
        if (n == "preferred_time") p.rules.preferredTime = w;
        else if (n == "student_gap") p.rules.studentGap = w;
        else if (n == "same_day_course") p.rules.sameDayCourse = w;
        else if (n == "teacher_overload") p.rules.teacherOverload = w;
        else if (n == "last_slot") p.rules.lastSlot = w;
        else if (n == "lab_misuse") p.rules.labMisuse = w;
        else throw std::runtime_error("rules.csv: unknown rule '" + n + "'");
    }
    if (p.courses.empty()) throw std::runtime_error("courses.csv has no courses");
    if (p.rooms.empty()) throw std::runtime_error("rooms.csv has no rooms");

    for (int c = 0; c < (int)p.courses.size(); ++c) {
        for (int s = 0; s < p.courses[c].sessions; ++s) p.sessionCourse.push_back(c);
        // Rooms that respect the lab rule and are big enough. If there are none,
        // allow every room; the cost function then reports the problem as a clash.
        std::vector<int> ok;
        for (int r = 0; r < (int)p.rooms.size(); ++r)
            if ((!p.courses[c].needsLab || p.rooms[r].isLab) &&
                p.rooms[r].capacity >= p.sections[p.courses[c].section].students) ok.push_back(r);
        if (ok.empty()) for (int r = 0; r < (int)p.rooms.size(); ++r) ok.push_back(r);
        p.suitableRooms.push_back(ok);
    }
    return p;
}

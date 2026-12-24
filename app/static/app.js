"use strict";
// Browser side of TimetablePro. The page keeps the last answer of the server in "S".
let S = null;
let currentTable = "courses";
let editing = null;       // ID of the row being edited, null for a new row
let movingId = null;      // class shown in the "Move class" dialog
let messageTimer = 0;

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const option = (value, text, selected) => `<option value="${esc(value)}"${selected ? " selected" : ""}>${esc(text)}</option>`;

const FIELDS = {
  course_id: "Course ID", course_name: "Course name", teacher_id: "Teacher", section_id: "Section",
  requires_lab: "Needs a lab", sessions_per_week: "Classes per week", preferred_slots: "Preferred times",
  teacher_name: "Name", max_per_day: "Maximum classes a day", section_name: "Name", students: "Students",
  room_id: "Room ID", room_name: "Name", is_lab: "Is a lab", capacity: "Seats"
};
const COLUMNS = {
  courses: ["course_id", "course_name", "teacher_id", "section_id", "requires_lab", "sessions_per_week", "preferred_slots"],
  teachers: ["teacher_id", "teacher_name", "max_per_day", "preferred_slots"],
  sections: ["section_id", "section_name", "students"],
  rooms: ["room_id", "room_name", "is_lab", "capacity"]
};
const ONE = { courses: "course", teachers: "teacher", sections: "section", rooms: "room" };
const DEFAULTS = { sessions_per_week: 2, max_per_day: 4, students: 40, capacity: 40 };
const LIMITS = { sessions_per_week: [1, 10], max_per_day: [1, 6], students: [1, 1000], capacity: [1, 1000] };
const RULES = {
  preferred_time: "Hold classes in the preferred times of the course or teacher",
  student_gap: "Avoid free hours between the classes of a section",
  same_day_course: "Do not hold the same course twice on one day",
  teacher_overload: "Do not exceed the teacher's maximum classes a day",
  last_slot: "Avoid the last hour of the day",
  lab_misuse: "Keep labs free of normal lectures"
};

// ---------- Talking to the server ----------
async function send(url, data) {
  const options = data === undefined ? {} : data instanceof FormData ? { method: "POST", body: data }
    : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) };
  let answer;
  try {
    answer = await (await fetch(url, options)).json();
  } catch {
    throw new Error("The server did not answer. Check that app.py is still running.");
  }
  if (!answer.ok) throw new Error(answer.error || "Unknown error.");
  return answer;
}

function say(text, bad = false) {
  const box = $("#message");
  clearTimeout(messageTimer);
  box.textContent = text;
  box.className = bad ? "bad" : "";
  box.hidden = !text;
  if (text && !bad) messageTimer = setTimeout(() => { box.hidden = true; }, 5000);
}

// Runs an action and shows its error, if any, at the top of the page.
async function attempt(action) {
  try { await action(); } catch (e) { say(e.message, true); }
}

function update(answer) {
  for (const key of ["tables", "rules", "timetable"]) if (answer[key]) S[key] = answer[key];
  showTimetable();
  showData();
  if (answer.rules) showRules();
}

// ---------- Timetable ----------
const nameOf = (kind, id) => {
  const row = S.tables[kind + "s"].find(r => r[kind + "_id"] === id);
  const name = row ? row[kind + "_name"] : "";
  return !name || name === id ? id : `${id} - ${name}`;
};

function showTimetable() {
  const t = S.timetable, has = t.rows.length > 0;
  $("#empty").hidden = has;
  $("#result").hidden = !has;
  if (!has) return;
  $("#outdated").hidden = !t.outdated;
  $("#undo").disabled = !t.can_undo;

  const m = t.meta, n = t.report.clashes.length;
  const stat = (value, text, cls = "") => `<div><b class="${cls}">${esc(value)}</b><span>${esc(text)}</span></div>`;
  $("#stats").innerHTML = stat(n, n === 1 ? "clash" : "clashes", n ? "bad-text" : "good")
    + stat(t.report.soft_cost, "preference points (0 is perfect)") + stat(t.rows.length, "classes a week")
    + stat(m.processes ?? "-", m.spawned ? `processes (${m.spawned} added during the run)` : "MPI processes")
    + stat(m.elapsed_seconds === undefined ? "-" : m.elapsed_seconds.toFixed(2) + " s", "search time");
  showSearch(m);
  fillWho();
  showGrid();
  showClashes();
}

function showSearch(m) {
  const h = m.history || [];
  if (!h.length) { $("#search").innerHTML = ""; return; }
  const W = 760, H = 220, L = 58, B = 34, T = 12, R = 14;
  const maxT = h[h.length - 1][0] || 1, maxC = Math.max(1, ...h.map(p => p[1]));
  const x = v => L + v / maxT * (W - L - R), y = v => H - B - v / maxC * (H - B - T);
  let path = `M${x(h[0][0])},${y(h[0][1])}`;
  for (const p of h.slice(1)) path += `H${x(p[0]).toFixed(1)}V${y(p[1]).toFixed(1)}`;
  const line = (v) => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="#d5dce6"/><text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${Math.round(v)}</text>`;
  const share = m.exchanges ? `The processes compared their results ${m.exchanges} times. A process continued from the shared best timetable ${m.adopted} times.`
    : "The processes worked alone and compared their results only at the end.";
  $("#search").innerHTML = `
    <svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Best cost during the search, from ${Math.round(h[0][1])} to ${Math.round(h[h.length - 1][1])}">
      ${line(0)}${line(maxC / 2)}${line(maxC)}
      <path d="${path}" fill="none" stroke="#1d4ed8" stroke-width="2.5"/>
      <text x="${L}" y="${H - 10}">0 s</text><text x="${W - R}" y="${H - 10}" text-anchor="end">${maxT.toFixed(2)} s</text>
      <text x="${(L + W - R) / 2}" y="${H - 10}" text-anchor="middle">Best cost found so far, over time</text>
    </svg>
    <p>${share} Together they tried ${Number(m.iterations).toLocaleString("en")} changes. Communication and waiting took at most ${m.comm_seconds.toFixed(3)} s in one process.</p>
    <p>Best cost of each process: ${m.process_best.map((c, i) => `process ${i}: <b>${Math.round(c)}</b>`).join(", ")}. Random seed: ${esc(m.seed)}.</p>`;
}

function fillWho() {
  const view = $("#view").value, sel = $("#who"), old = sel.value;
  const ids = [...new Set(S.timetable.rows.map(r => r[view + "_id"]))].sort((a, b) => a.localeCompare(b, "en", { numeric: true }));
  sel.innerHTML = ids.map(id => option(id, nameOf(view, id))).join("") + option("", "All " + view + "s");
  sel.value = ids.includes(old) || (old === "" && sel.dataset.ready) ? old : ids[0];
  sel.dataset.ready = "1";
}

function visibleRows() {
  const view = $("#view").value, who = $("#who").value;
  return S.timetable.rows.filter(r => !who || r[view + "_id"] === who);
}

function showGrid() {
  const rows = visibleRows(), bad = new Set(S.timetable.report.clashes.flatMap(c => c.sessions));
  if ($("#layout").value === "list") {
    $("#grid").innerHTML = `<table><thead><tr><th>Day</th><th>Time</th><th>Course</th><th>Section</th><th>Teacher</th><th>Room</th><th></th></tr></thead><tbody>` +
      rows.map(r => `<tr><td>${r.day}</td><td>${r.slot_time}</td><td>${esc(r.course_id)} ${esc(r.course_name)}${bad.has(r.session_id) ? ' <b class="bad-text">Clash</b>' : ""}</td>
        <td>${esc(r.section_id)}</td><td>${esc(nameOf("teacher", r.teacher_id))}</td><td>${esc(r.room_name)}</td>
        <td class="actions"><button type="button" data-session="${r.session_id}">Move</button></td></tr>`).join("") + "</tbody></table>";
    return;
  }
  const card = r => `<button type="button" draggable="true" class="class${r.is_lab_course === "1" ? " lab" : ""}${bad.has(r.session_id) ? " clash" : ""}" data-session="${r.session_id}">
      <b>${esc(r.course_id)} ${esc(r.course_name)}</b>${esc([r.section_id, r.teacher_id, r.room_name].join(", "))}</button>`;
  $("#grid").innerHTML = `<table class="week"><thead><tr><th>Time</th>${S.days.map(d => `<th>${d}</th>`).join("")}</tr></thead><tbody>` +
    S.times.map((time, i) => `<tr${i === 4 ? ' class="lunch"' : ""}><th>${time}</th>` + S.days.map(day =>
      `<td data-day="${day}" data-time="${time}">${rows.filter(r => r.day === day && r.slot_time === time).map(card).join("")}</td>`).join("") + "</tr>").join("") +
    `</tbody></table><div class="legend"><span><i></i>Lecture</span><span><i class="lab"></i>Lab course</span><span><i class="clash"></i>Clash</span><span>The thick line is the lunch break.</span></div>`;
}

function showClashes() {
  const r = S.timetable.report;
  const table = (items, points) => `<div class="scroll"><table><thead><tr><th>Type</th><th>Details</th>${points ? "<th>Points</th>" : ""}</tr></thead><tbody>` +
    items.map(c => `<tr><td>${esc(c.type)}</td><td>${esc(c.text)}</td>${points ? `<td>${c.points}</td>` : ""}</tr>`).join("") + "</tbody></table></div>";
  $("#clashes").innerHTML = (r.clashes.length ? `<p class="bad-text"><b>${r.clashes.length} clash(es) must be fixed.</b></p>` + table(r.clashes)
    : `<p class="good"><b>No clashes.</b> No teacher, section or room is used twice at the same time, labs are correct and every room is big enough.</p>`)
    + (r.warnings.length ? `<details${r.clashes.length ? "" : " open"}><summary>${r.warnings.length} preference(s) not met</summary>${table(r.warnings, true)}</details>`
      : "<p>All preferences are met.</p>");
}

async function moveClass(data) {
  const answer = await send("/api/move", data);
  update(answer);
  const n = S.timetable.report.clashes.length;
  say([answer.message, n ? `There ${n === 1 ? "is 1 clash" : `are ${n} clashes`} now. See the clash report, or press Undo move.` : "Class moved. No clashes."].filter(Boolean).join(" "), n > 0);
}

function openMove(id) {
  const r = S.timetable.rows.find(x => x.session_id === id), f = $("#moveForm");
  movingId = id;
  $("#moveTitle").textContent = `${r.course_id} ${r.course_name}, ${r.section_id}, ${nameOf("teacher", r.teacher_id)}`;
  f.day.innerHTML = S.days.map(d => option(d, d, d === r.day)).join("");
  f.slot_time.innerHTML = S.times.map(t => option(t, t, t === r.slot_time)).join("");
  f.room_id.innerHTML = option("", `${r.room_name}, or another free room if it is taken`) +
    S.tables.rooms.map(m => option(m.room_id, `${m.room_name} (${m.is_lab === "1" ? "lab, " : ""}${m.capacity} seats)`)).join("");
  $(".error", f).textContent = "";
  $("#moveDialog").showModal();
}

// ---------- Data ----------
function cellText(col, value) {
  if (col === "requires_lab" || col === "is_lab") return value === "1" ? "Yes" : "No";
  if (col === "teacher_id" && currentTable === "courses") return nameOf("teacher", value);
  if (col === "preferred_slots") return value ? value.split(";").map(s => s.length > 3 ? `${s.slice(0, 3)} ${S.times[s[3] - 1].slice(0, 5)}` : s).join(", ") : "-";
  return value;
}

function showData() {
  const cols = COLUMNS[currentTable], rows = S.tables[currentTable];
  $("#addRow").textContent = "Add " + ONE[currentTable];
  $$("#tableTabs button").forEach(b => b.setAttribute("aria-pressed", b.dataset.table === currentTable));
  $("#dataTable").innerHTML = rows.length ? `<table><thead><tr>${cols.map(c => `<th>${FIELDS[c]}</th>`).join("")}<th></th></tr></thead><tbody>` +
    rows.map(r => `<tr>${cols.map(c => `<td>${esc(cellText(c, r[c]))}</td>`).join("")}
      <td class="actions"><button type="button" data-edit="${esc(r[cols[0]])}">Edit</button> <button type="button" data-delete="${esc(r[cols[0]])}">Delete</button></td></tr>`).join("") + "</tbody></table>"
    : `<p>There are no ${currentTable} yet.</p>`;
}

function picker(value) {
  const chosen = new Set();
  (value || "").split(";").filter(Boolean).forEach(s => s.length > 3 ? chosen.add(s) : S.times.forEach((_, i) => chosen.add(s + (i + 1))));
  return `<fieldset class="picker"><legend>Preferred times (optional). Tick nothing if any time is fine.</legend>
    <table><tr><th></th>${S.days.map(d => `<th>${d}</th>`).join("")}</tr>${S.times.map((t, i) => `<tr><th>${t}</th>${S.days.map(d =>
    `<td><input type="checkbox" value="${d}${i + 1}" aria-label="${d} ${t}"${chosen.has(d + (i + 1)) ? " checked" : ""}></td>`).join("")}</tr>`).join("")}</table></fieldset>`;
}

function openRow(id) {
  editing = id;
  const cols = COLUMNS[currentTable], row = id === null ? {} : S.tables[currentTable].find(r => r[cols[0]] === id);
  if (currentTable === "courses" && (!S.tables.teachers.length || !S.tables.sections.length)) {
    say("Add at least one teacher and one section first.", true);
    return;
  }
  $("#rowForm h2").textContent = (id === null ? "Add " : "Edit ") + ONE[currentTable];
  $("#rowForm .error").textContent = "";
  $("#rowFields").innerHTML = cols.map((c, i) => {
    const value = row[c] ?? DEFAULTS[c] ?? "", text = i === 0 ? FIELDS[c].replace(/^(Teacher|Section)$/, "$1 ID") : FIELDS[c];
    if (c === "preferred_slots") return picker(value);
    if (c === "requires_lab" || c === "is_lab") return `<label>${text}<select name="${c}">${option("0", "No", value !== "1")}${option("1", "Yes", value === "1")}</select></label>`;
    if (i > 0 && c.endsWith("_id")) {
      const kind = c.replace("_id", "");
      return `<label>${text}<select name="${c}">${S.tables[kind + "s"].map(r => option(r[c], nameOf(kind, r[c]), r[c] === value)).join("")}</select></label>`;
    }
    if (LIMITS[c]) return `<label>${text}<input name="${c}" type="number" min="${LIMITS[c][0]}" max="${LIMITS[c][1]}" value="${esc(value)}" required></label>`;
    return `<label>${text}<input name="${c}" maxlength="${c.endsWith("_id") ? 30 : 80}" value="${esc(value)}" required></label>`;
  }).join("");
  $("#rowDialog").showModal();
}

// ---------- Rules ----------
function showRules() {
  $("#rulesList").innerHTML = Object.entries(RULES).map(([name, text]) =>
    `<label class="rule">${text}<input name="${name}" type="number" min="0" max="20" value="${S.rules[name]}" required></label>`).join("");
}

// ---------- Events ----------
$$("nav button").forEach(b => b.addEventListener("click", () => {
  $$("nav button").forEach(x => x.setAttribute("aria-selected", x === b));
  $$("main > section").forEach(s => { s.hidden = s.id !== "tab-" + b.dataset.tab; });
}));

$("#generateForm").mode.addEventListener("change", e => {
  $$("[data-mode]").forEach(l => { l.hidden = l.dataset.mode !== e.target.value; });
});
$("#generateForm").addEventListener("submit", e => {
  e.preventDefault();
  const button = $("button[type=submit]", e.target);
  attempt(async () => {
    button.disabled = true;
    button.textContent = "Generating...";
    say("");
    try {
      update(await send("/api/generate", Object.fromEntries(new FormData(e.target))));
      const n = S.timetable.report.clashes.length, w = S.timetable.meta.warnings || [];
      say([n ? `Timetable ready, but ${n} clash(es) are left. Try more time or more rooms.` : "Timetable ready. No clashes.", ...w].join("\n"), n > 0);
    } finally {
      button.disabled = false;
      button.textContent = "Generate timetable";
    }
  });
});

$("#view").addEventListener("change", () => { $("#who").dataset.ready = ""; fillWho(); showGrid(); });
$("#who").addEventListener("change", showGrid);
$("#layout").addEventListener("change", showGrid);
$("#undo").addEventListener("click", () => attempt(async () => { update(await send("/api/undo", {})); say("The last move was undone."); }));
$("#pdfAll").addEventListener("click", () => { location.href = "/export/pdf?view=" + $("#view").value; });
$("#pdfOne").addEventListener("click", () => { location.href = "/export/pdf?" + new URLSearchParams({ view: $("#view").value, id: $("#who").value }); });

const grid = $("#grid");
grid.addEventListener("click", e => { const c = e.target.closest("[data-session]"); if (c) openMove(c.dataset.session); });
grid.addEventListener("dragstart", e => {
  const c = e.target.closest("[data-session]");
  if (c) { e.dataTransfer.setData("text/plain", c.dataset.session); e.dataTransfer.effectAllowed = "move"; }
});
const clearOver = () => $$(".over", grid).forEach(c => c.classList.remove("over"));
grid.addEventListener("dragover", e => {
  const cell = e.target.closest("td[data-day]");
  if (!cell) return;
  e.preventDefault();
  if (!cell.classList.contains("over")) { clearOver(); cell.classList.add("over"); }
});
grid.addEventListener("dragend", clearOver);
grid.addEventListener("drop", e => {
  const cell = e.target.closest("td[data-day]");
  if (!cell) return;
  e.preventDefault();
  clearOver();
  const id = e.dataTransfer.getData("text/plain"), r = S.timetable.rows.find(x => x.session_id === id);
  if (r && (r.day !== cell.dataset.day || r.slot_time !== cell.dataset.time))
    attempt(() => moveClass({ session_id: id, day: cell.dataset.day, slot_time: cell.dataset.time }));
});

$("#moveForm").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    await moveClass({ session_id: movingId, ...Object.fromEntries(new FormData(e.target)) });
    $("#moveDialog").close();
  } catch (err) { $(".error", e.target).textContent = err.message; }
});
$$("[data-close]").forEach(b => b.addEventListener("click", () => b.closest("dialog").close()));

$("#tableTabs").addEventListener("click", e => { if (e.target.dataset.table) { currentTable = e.target.dataset.table; showData(); } });
$("#addRow").addEventListener("click", () => openRow(null));
$("#exportBtn").addEventListener("click", () => { location.href = `/api/data/${currentTable}/export`; });
$("#importBtn").addEventListener("click", () => {
  if (confirm(`The CSV file will replace all ${currentTable}. Its first line must contain the column names, as in Export CSV. Continue?`)) $("#importFile").click();
});
$("#importFile").addEventListener("change", e => attempt(async () => {
  const data = new FormData();
  data.append("file", e.target.files[0]);
  e.target.value = "";
  const answer = await send(`/api/data/${currentTable}/import`, data);
  update(answer);
  say(`${answer.count} ${currentTable} imported.`);
}));
$("#dataTable").addEventListener("click", e => {
  const { edit, delete: del } = e.target.dataset;
  if (edit !== undefined) openRow(edit);
  if (del !== undefined && confirm(`Delete ${ONE[currentTable]} ${del}?`))
    attempt(async () => { update(await send(`/api/data/${currentTable}/delete`, { id: del })); say(`${del} was deleted.`); });
});
$("#rowForm").addEventListener("submit", async e => {
  e.preventDefault();
  const row = Object.fromEntries(new FormData(e.target));
  if (COLUMNS[currentTable].includes("preferred_slots")) row.preferred_slots = $$(".picker input:checked").map(x => x.value).join(";");
  try {
    update(await send("/api/data/" + currentTable, { row, original_id: editing }));
    $("#rowDialog").close();
    say("Saved.");
  } catch (err) { $(".error", e.target).textContent = err.message; }
});
$$("[data-sample]").forEach(b => b.addEventListener("click", () => {
  if (confirm("This replaces all your data with the sample. Continue?"))
    attempt(async () => { update(await send("/api/sample", { name: b.dataset.sample })); say("Sample data loaded. Now generate a timetable."); });
}));
$("#rulesForm").addEventListener("submit", e => {
  e.preventDefault();
  attempt(async () => { update(await send("/api/rules", Object.fromEntries(new FormData(e.target)))); say("Rules saved."); });
});

attempt(async () => {
  S = await send("/api/state");
  $("#cpuHint").textContent = `This computer has ${S.cpu_count} logical CPUs. More processes than CPUs share the same cores, so they do not make the search faster.`;
  update(S);
});

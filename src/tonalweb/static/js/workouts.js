// Workouts table: one row per workout, sortable and filterable, with totals for what's shown.
(function () {
  "use strict";

  var H = window.TonalWebHistory;
  var app = document.getElementById("workouts-app");
  if (!app || !H) return;

  var userId = app.getAttribute("data-user");
  var dataVersion = app.getAttribute("data-version");
  var els = {
    summary: document.getElementById("history-summary"),
    loading: document.getElementById("history-loading"),
    error: document.getElementById("history-error"),
    body: document.getElementById("workouts-body"),
    wrap: document.getElementById("table-wrap"),
    kpis: document.getElementById("workout-kpis"),
    table: document.getElementById("workouts-table"),
    rows: document.querySelector("#workouts-table tbody"),
    empty: document.getElementById("table-empty"),
    reload: document.getElementById("reload-history"),
    exportButton: document.getElementById("export-history"),
    clear: document.getElementById("f-clear")
  };
  var filters = {
    q: document.getElementById("f-search"),
    w: document.getElementById("f-window"),
    source: document.getElementById("f-source"),
    program: document.getElementById("f-program"),
    coach: document.getElementById("f-coach"),
    target: document.getElementById("f-target"),
    body: document.getElementById("f-body"),
    prs: document.getElementById("f-prs")
  };
  var DEFAULTS = { q: "", w: "all", source: "", program: "", coach: "", target: "", body: "", prs: "" };
  var TEXT_COLUMNS = { name: true, program: true, coach: true, source: true };

  var data = null;
  var movementsById = {};
  var sort = { key: "when", dir: "desc" };

  function readUrl() {
    var params = new URLSearchParams(window.location.search);
    Object.keys(filters).forEach(function (name) { if (params.has(name)) filters[name].value = params.get(name); });
    if (params.has("sort")) sort.key = params.get("sort");
    if (params.get("dir") === "asc" || params.get("dir") === "desc") sort.dir = params.get("dir");
  }

  function writeUrl() {
    var params = new URLSearchParams();
    Object.keys(filters).forEach(function (name) {
      var value = filters[name].value;
      if (value && value !== DEFAULTS[name]) params.set(name, value);
    });
    if (sort.key !== "when" || sort.dir !== "desc") { params.set("sort", sort.key); params.set("dir", sort.dir); }
    var query = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (query ? "?" + query : ""));
  }

  function uniqueSorted(list) {
    var seen = {};
    list.forEach(function (v) { if (v) seen[v] = true; });
    return Object.keys(seen).sort(function (a, b) { return a.localeCompare(b); });
  }

  function fillSelect(select, values) {
    while (select.options.length > 1) select.remove(1);
    values.forEach(function (value) {
      var option = document.createElement("option");
      option.value = value;
      option.textContent = value;
      select.appendChild(option);
    });
  }

  function regionsOf(workout) {
    return uniqueSorted(workout.movements.map(function (id) { return (movementsById[id] || {}).bodyRegion; }));
  }

  function populateOptions() {
    var pending = new URLSearchParams(window.location.search);
    fillSelect(filters.source, uniqueSorted(data.workouts.map(function (w) { return w.source; })));
    fillSelect(filters.program, uniqueSorted(data.workouts.map(function (w) { return w.program; })));
    fillSelect(filters.coach, uniqueSorted(data.workouts.map(function (w) { return w.coach; })));
    fillSelect(filters.target, uniqueSorted(data.workouts.map(function (w) { return w.targetArea; })));
    fillSelect(filters.body, uniqueSorted(data.movements.map(function (m) { return m.sessions.length ? m.bodyRegion : null; })));
    ["source", "program", "coach", "target", "body"].forEach(function (name) { if (pending.has(name)) filters[name].value = pending.get(name); });
  }

  function toRow(workout) {
    var names = workout.movements.map(function (id) { return (movementsById[id] || {}).name || ""; });
    return {
      workout: workout,
      id: workout.id,
      when: workout.date + " " + workout.time,
      name: workout.name || "Workout",
      program: workout.program || "",
      coach: workout.coach || "",
      source: workout.source || "",
      duration: workout.duration,
      tension: workout.timeUnderTension,
      movementCount: workout.movements.length,
      sets: workout.sets,
      volume: workout.volume,
      prCount: workout.prs.length,
      regions: regionsOf(workout),
      search: [workout.name, workout.type, workout.targetArea, workout.level, workout.program, workout.coach,
        workout.source].concat(names).join(" ").toLowerCase()
    };
  }

  function matches(row) {
    var start = H.windowStart(filters.w.value);
    if (start && row.workout.date < start) return false;
    if (filters.source.value && row.workout.source !== filters.source.value) return false;
    if (filters.program.value && row.workout.program !== filters.program.value) return false;
    if (filters.coach.value && row.workout.coach !== filters.coach.value) return false;
    if (filters.target.value && row.workout.targetArea !== filters.target.value) return false;
    if (filters.body.value && row.regions.indexOf(filters.body.value) < 0) return false;
    if (filters.prs.value === "yes" && !row.prCount) return false;
    var q = filters.q.value.trim().toLowerCase();
    if (q && q.split(/\s+/).some(function (word) { return row.search.indexOf(word) < 0; })) return false;
    return true;
  }

  function compare(a, b) {
    var x = a[sort.key], y = b[sort.key];
    var xEmpty = x === null || x === undefined || x === "", yEmpty = y === null || y === undefined || y === "";
    if (xEmpty && yEmpty) return b.when.localeCompare(a.when);
    if (xEmpty) return 1;
    if (yEmpty) return -1;
    var result = typeof x === "string" ? x.localeCompare(y) : x - y;
    if (result === 0) return b.when.localeCompare(a.when);
    return sort.dir === "asc" ? result : -result;
  }

  function fmtDuration(seconds) {
    if (!seconds) return "—";
    var minutes = Math.round(seconds / 60);
    var hours = Math.floor(minutes / 60);
    return hours ? hours + "h " + String(minutes % 60).padStart(2, "0") + "m" : minutes + "m";
  }

  function cell(tr, content, className) {
    var td = document.createElement("td");
    if (content instanceof Node) td.appendChild(content); else td.textContent = content;
    if (className) td.className = className;
    tr.appendChild(td);
    return td;
  }

  function kpi(label, value, note) {
    var card = document.createElement("div");
    card.className = "kpi";
    var span = document.createElement("span"); span.textContent = label;
    var b = document.createElement("b"); b.textContent = value;
    card.appendChild(span); card.appendChild(b);
    if (note) { var small = document.createElement("small"); small.textContent = note; card.appendChild(small); }
    return card;
  }

  function renderKpis(rows) {
    var seconds = 0, volume = 0, prs = 0, tension = 0, tensionCount = 0, weeks = {};
    rows.forEach(function (r) {
      seconds += r.duration || 0; volume += r.volume || 0; prs += r.prCount;
      if (r.tension) { tension += r.tension; tensionCount += 1; }   // the average skips workouts Tonal has none for
      var d = new Date(r.workout.date + "T12:00:00");
      d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
      weeks[d.toDateString()] = true;
    });
    var weekCount = Object.keys(weeks).length;
    els.kpis.replaceChildren(
      kpi("Workouts", H.fmtNumber(rows.length), weekCount ? (rows.length / weekCount).toFixed(1) + " per active week" : ""),
      kpi("Time trained", fmtDuration(seconds), rows.length ? "avg " + fmtDuration(seconds / rows.length) : ""),
      kpi("Time under tension", fmtDuration(tension), tensionCount ? "avg " + fmtDuration(tension / tensionCount) : ""),
      kpi("Volume (lbs)", H.fmtNumber(volume), rows.length ? "avg " + H.fmtNumber(volume / rows.length) : ""),
      kpi("1RM PRs", H.fmtNumber(prs), "")
    );
  }

  // A program or coach name that narrows the table to just theirs.
  function filterLink(name, value) {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "filter-link";
    button.textContent = value;
    button.title = "Show only " + (name === "coach" ? "workouts with " : "") + value;
    button.addEventListener("click", function (event) {
      event.stopPropagation();
      filters[name].value = value;
      render();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
    return button;
  }

  // A program's name opens its page; without an ID it narrows the table instead.
  function programLink(workout) {
    if (!workout.programId) return filterLink("program", workout.program);
    var a = document.createElement("a");
    a.className = "filter-link";
    a.href = "/programs/" + encodeURIComponent(workout.programId);
    a.textContent = workout.program;
    a.title = "Your progress through " + workout.program;
    return a;
  }

  // A coach's name opens their page; without an ID it narrows the table instead.
  function coachLink(workout) {
    if (!workout.coachId) return filterLink("coach", workout.coach);
    var a = document.createElement("a");
    a.className = "filter-link";
    a.href = "/coaches/" + encodeURIComponent(workout.coachId);
    a.textContent = workout.coach;
    a.title = "Everything you've done with " + workout.coach;
    return a;
  }

  function renderFocus(rows) {
    var banner = document.getElementById("focus-banner");
    var coach = filters.coach.value, program = filters.program.value;
    if (!coach && !program) { banner.hidden = true; return; }
    var programs = uniqueSorted(rows.map(function (r) { return r.workout.program; }));
    var coaches = uniqueSorted(rows.map(function (r) { return r.workout.coach; }));
    var first = rows.length ? rows[rows.length - 1].workout.date : null, last = rows.length ? rows[0].workout.date : null;
    rows.forEach(function (r) {
      if (!first || r.workout.date < first) first = r.workout.date;
      if (!last || r.workout.date > last) last = r.workout.date;
    });
    banner.replaceChildren();
    var title = document.createElement("h2");
    title.textContent = coach && program ? program + " with " + coach : coach || program;
    var kicker = document.createElement("p");
    kicker.className = "section-kicker";
    kicker.textContent = coach && !program ? "Coach" : "Program";
    var note = document.createElement("p");
    note.className = "muted";
    var parts = [H.fmtNumber(rows.length) + " workout" + (rows.length === 1 ? "" : "s")];
    if (rows.length) parts.push(H.fmtDate(first) + " – " + H.fmtDate(last));
    if (coach && !program) parts.push(programs.length ? programs.length + " program" + (programs.length === 1 ? "" : "s") + ": " + programs.join(", ") : "no programs, single workouts only");
    if (program && !coach && coaches.length) parts.push("Coach" + (coaches.length === 1 ? ": " : "es: ") + coaches.join(", "));
    note.textContent = parts.join(" · ");
    var clear = document.createElement("button");
    clear.type = "button";
    clear.className = "btn btn-ghost btn-small";
    clear.textContent = "Show all workouts";
    clear.addEventListener("click", function () { filters.coach.value = ""; filters.program.value = ""; render(); });
    var text = document.createElement("div");
    text.appendChild(kicker); text.appendChild(title); text.appendChild(note);
    banner.appendChild(text);
    banner.appendChild(clear);
    banner.hidden = false;
  }

  function shownRows() { return data.workouts.map(toRow).filter(matches).sort(compare); }

  function render() {
    if (!data) return;
    var rows = shownRows();
    els.exportButton.disabled = !rows.length;
    var fragment = document.createDocumentFragment();
    rows.forEach(function (row) {
      var w = row.workout;
      var tr = document.createElement("tr");
      tr.className = "row-link";
      tr.setAttribute("data-href", "/workouts/" + encodeURIComponent(w.id));
      cell(tr, H.fmtDate(w.date) + (w.time ? " · " + w.time : ""));
      var name = document.createElement("span");
      var link = document.createElement("a");
      link.href = "/workouts/" + encodeURIComponent(w.id);
      link.textContent = row.name;
      name.appendChild(link);
      if (w.recovery) {
        var recovery = document.createElement("span");
        recovery.className = "tag-inline tag-recovery";
        recovery.textContent = "Recovery";
        recovery.title = "Done in recovery mode: left out of strength trends";
        name.appendChild(recovery);
      }
      if (w.level) {
        var level = document.createElement("span");
        level.className = "tag-inline";
        level.textContent = w.level;
        name.appendChild(level);
      }
      cell(tr, row.program ? programLink(w) : "—");
      cell(tr, row.coach ? coachLink(w) : "—");
      cell(tr, name);
      var source = document.createElement("span");
      source.className = "source source-" + (w.source || "other").toLowerCase().replace(/\s+/g, "-");
      source.textContent = w.source || "—";
      cell(tr, source);
      cell(tr, fmtDuration(w.duration), "col-num");
      cell(tr, H.fmtNumber(row.movementCount), "col-num");
      cell(tr, H.fmtNumber(w.sets), "col-num");
      cell(tr, H.fmtNumber(w.volume), "col-num");
      var prs = document.createDocumentFragment();
      if (row.prCount) {
        var badge = document.createElement("span");
        badge.className = "delta delta-pr";
        badge.textContent = row.prCount + (row.prCount === 1 ? " PR" : " PRs");
        badge.title = w.prs.map(function (id) { return (movementsById[id] || {}).name || id; }).join(", ");
        prs.appendChild(badge);
      } else {
        prs.appendChild(document.createTextNode("—"));
      }
      cell(tr, prs, "col-num");
      fragment.appendChild(tr);
    });
    els.rows.replaceChildren(fragment);
    els.empty.hidden = rows.length > 0;
    renderKpis(rows);
    renderFocus(rows);

    els.table.querySelectorAll("th[data-sort]").forEach(function (th) {
      var key = th.getAttribute("data-sort");
      th.setAttribute("aria-sort", key === sort.key ? (sort.dir === "asc" ? "ascending" : "descending") : "none");
    });
    els.summary.textContent = H.fmtNumber(rows.length) + " of " + H.fmtNumber(data.workoutCount) +
      " workouts shown, from " + H.fmtDate(data.firstDate) + " to " + H.fmtDate(data.lastDate) + ".";
    writeUrl();
  }

  els.table.querySelectorAll("th[data-sort]").forEach(function (th) {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "sort-button";
    while (th.firstChild) button.appendChild(th.firstChild);
    th.appendChild(button);
    button.addEventListener("click", function () {
      var key = th.getAttribute("data-sort");
      if (sort.key === key) sort.dir = sort.dir === "asc" ? "desc" : "asc";
      else { sort.key = key; sort.dir = TEXT_COLUMNS[key] ? "asc" : "desc"; }
      render();
    });
  });

  els.rows.addEventListener("click", function (event) {
    if (event.target.closest("a")) return;
    var tr = event.target.closest("tr[data-href]");
    if (!tr) return;
    if (event.metaKey || event.ctrlKey) window.open(tr.getAttribute("data-href"), "_blank");
    else window.location.href = tr.getAttribute("data-href");
  });

  var searchTimer = null;
  filters.q.addEventListener("input", function () { clearTimeout(searchTimer); searchTimer = setTimeout(render, 120); });
  Object.keys(filters).forEach(function (name) { if (name !== "q") filters[name].addEventListener("change", render); });
  els.clear.addEventListener("click", function () {
    Object.keys(filters).forEach(function (name) { filters[name].value = DEFAULTS[name]; });
    render();
  });

  function start(force) {
    els.loading.hidden = false;
    els.error.hidden = true;
    els.reload.disabled = true;
    if (data) els.wrap.classList.add("is-refreshing");
    H.load(userId, force, dataVersion).then(function (result) {
      data = result;
      movementsById = {};
      data.movements.forEach(function (m) { movementsById[m.id] = m; });
      populateOptions();
      els.body.hidden = false;
      render();
    }).catch(function (error) {
      els.error.textContent = error.message;
      els.error.hidden = false;
      if (!data) els.summary.textContent = "We couldn't load your history.";
    }).finally(function () {
      els.loading.hidden = true;
      els.reload.disabled = false;
      els.wrap.classList.remove("is-refreshing");
    });
  }

  els.reload.addEventListener("click", function () { start(true); });
  els.exportButton.addEventListener("click", function () {
    if (data) window.TonalWebExport.workouts(data, shownRows().map(function (row) { return row.workout; }));
  });
  readUrl();
  start(false);
})();

// Programs table: one row per program you've started, with how far you got and your totals in it.
(function () {
  "use strict";

  var H = window.TonalWebHistory;
  var app = document.getElementById("programs-app");
  if (!app || !H) return;

  var els = {
    summary: document.getElementById("history-summary"),
    loading: document.getElementById("history-loading"),
    error: document.getElementById("history-error"),
    body: document.getElementById("programs-body"),
    kpis: document.getElementById("program-kpis"),
    table: document.getElementById("programs-table"),
    rows: document.querySelector("#programs-table tbody"),
    empty: document.getElementById("table-empty"),
    reload: document.getElementById("reload-history"),
    clear: document.getElementById("f-clear")
  };
  var filters = {
    q: document.getElementById("f-search"),
    status: document.getElementById("f-status"),
    coach: document.getElementById("f-coach"),
    w: document.getElementById("f-window")
  };
  var DEFAULTS = { q: "", status: "", coach: "", w: "all" };
  var TEXT_COLUMNS = { name: true, coach: true, level: true };

  var rows = [];
  var sort = { key: "last", dir: "desc" };

  function readUrl() {
    var params = new URLSearchParams(window.location.search);
    Object.keys(filters).forEach(function (name) { if (params.has(name)) filters[name].value = params.get(name); });
    if (params.has("sort")) sort.key = params.get("sort");
    if (params.get("dir") === "asc" || params.get("dir") === "desc") sort.dir = params.get("dir");
  }

  function writeUrl() {
    var params = new URLSearchParams();
    Object.keys(filters).forEach(function (name) {
      if (filters[name].value && filters[name].value !== DEFAULTS[name]) params.set(name, filters[name].value);
    });
    if (sort.key !== "last" || sort.dir !== "desc") { params.set("sort", sort.key); params.set("dir", sort.dir); }
    var query = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (query ? "?" + query : ""));
  }

  function titleCase(text) { return text ? text.charAt(0) + text.slice(1).toLowerCase() : ""; }

  function buildRows(data, programs) {
    var byProgram = {};
    data.workouts.forEach(function (w) {
      if (w.programId) (byProgram[w.programId] = byProgram[w.programId] || []).push(w);
    });
    return Object.keys(byProgram).map(function (id) {
      var workouts = byProgram[id];
      var program = programs[id] || { id: id, name: workouts[0].program || "Program", sessions: [] };
      var done = H.sessionsDone(program, workouts);
      var total = program.sessions.length;
      var doneCount = program.sessions.filter(function (s) { return done[s.workoutId]; }).length;
      var row = {
        id: id, program: program, workouts: workouts,
        name: program.name, coach: workouts[0].coach || "", coachId: workouts[0].coachId,
        level: titleCase(program.level), weeks: program.weeks, perWeek: program.workoutsPerWeek,
        length: program.weeks || 0, total: total, doneCount: doneCount,
        progress: total ? doneCount / total : 0, finished: total > 0 && doneCount === total,
        seconds: 0, volume: 0, prs: 0, first: workouts[0].date, last: workouts[0].date
      };
      workouts.forEach(function (w) {
        row.seconds += w.duration || 0; row.volume += w.volume || 0; row.prs += w.prs.length;
        if (w.date < row.first) row.first = w.date;
        if (w.date > row.last) row.last = w.date;
      });
      row.search = [row.name, row.coach, row.level].join(" ").toLowerCase();
      return row;
    });
  }

  function matches(row) {
    var start = H.windowStart(filters.w.value);
    if (start && row.last < start) return false;
    if (filters.status.value === "done" && !row.finished) return false;
    if (filters.status.value === "open" && row.finished) return false;
    if (filters.coach.value && row.coach !== filters.coach.value) return false;
    var q = filters.q.value.trim().toLowerCase();
    return !q || q.split(/\s+/).every(function (word) { return row.search.indexOf(word) >= 0; });
  }

  function compare(a, b) {
    var x = a[sort.key], y = b[sort.key];
    var result = typeof x === "string" ? x.localeCompare(y) : (x || 0) - (y || 0);
    if (result === 0) return b.last.localeCompare(a.last);
    return sort.dir === "asc" ? result : -result;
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

  function progressCell(row) {
    var wrap = document.createElement("span");
    wrap.className = "share";
    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 100 8");
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("class", "share-bar");
    svg.setAttribute("aria-hidden", "true");
    var track = document.createElementNS(svg.namespaceURI, "rect");
    track.setAttribute("width", "100"); track.setAttribute("height", "8"); track.setAttribute("rx", "4");
    track.setAttribute("class", "split-track");
    svg.appendChild(track);
    if (row.progress > 0) {
      var fill = document.createElementNS(svg.namespaceURI, "rect");
      fill.setAttribute("width", String(Math.max(2, row.progress * 100)));
      fill.setAttribute("height", "8"); fill.setAttribute("rx", "4");
      fill.setAttribute("class", "split-fill");
      svg.appendChild(fill);
    }
    var label = document.createElement("span");
    label.className = row.finished ? "share-value is-done" : "share-value";
    label.textContent = row.total ? (row.finished ? "Finished" : row.doneCount + " of " + row.total) : "—";
    wrap.appendChild(svg); wrap.appendChild(label);
    return wrap;
  }

  // "Oct 11 – Nov 12, 2026", or both years when they differ, or one date for a single day.
  function dateRange(first, last) {
    if (first === last) return H.fmtDate(first);
    var start = new Date(first + "T12:00:00");
    var sameYear = first.slice(0, 4) === last.slice(0, 4);
    return start.toLocaleDateString(undefined, sameYear ? { month: "short", day: "numeric" } : { month: "short", day: "numeric", year: "numeric" }) +
      " – " + H.fmtDate(last);
  }

  function render() {
    var shown = rows.filter(matches).sort(compare);
    var finished = shown.filter(function (r) { return r.finished; }).length;
    var sessions = 0, totalSessions = 0, workouts = 0;
    shown.forEach(function (r) { sessions += r.doneCount; totalSessions += r.total; workouts += r.workouts.length; });
    els.kpis.replaceChildren(
      kpi("Programs", H.fmtNumber(shown.length), ""),
      kpi("Finished", H.fmtNumber(finished), shown.length ? Math.round((finished / shown.length) * 100) + "% of these" : ""),
      kpi("Sessions done", H.fmtNumber(sessions), totalSessions ? "of " + H.fmtNumber(totalSessions) + " in these programs" : ""),
      kpi("Program workouts", H.fmtNumber(workouts), workouts > sessions ? H.fmtNumber(workouts - sessions) + (workouts - sessions === 1 ? " was a repeat" : " were repeats") : "")
    );

    els.rows.replaceChildren();
    shown.forEach(function (row) {
      var tr = document.createElement("tr");
      tr.className = "row-link";
      tr.setAttribute("data-href", "/programs/" + encodeURIComponent(row.id));
      var name = document.createElement("a");
      name.href = tr.getAttribute("data-href");
      name.textContent = row.name;
      cell(tr, name, "col-name");
      if (row.coachId) {
        var coach = document.createElement("a");
        coach.className = "filter-link";
        coach.href = "/coaches/" + encodeURIComponent(row.coachId);
        coach.textContent = row.coach;
        cell(tr, coach);
      } else {
        cell(tr, row.coach || "—");
      }
      cell(tr, row.level || "—", "muted");
      cell(tr, row.weeks ? row.weeks + " wk" + (row.perWeek ? " × " + row.perWeek : "") : "—", "col-num");
      cell(tr, progressCell(row));
      cell(tr, H.fmtNumber(row.workouts.length), "col-num");
      cell(tr, H.fmtDuration(row.seconds), "col-num");
      cell(tr, H.fmtNumber(row.volume), "col-num");
      cell(tr, row.prs ? H.fmtNumber(row.prs) : "—", "col-num");
      cell(tr, dateRange(row.first, row.last), "col-num col-date");
      els.rows.appendChild(tr);
    });
    els.empty.hidden = shown.length > 0;

    els.table.querySelectorAll("th[data-sort]").forEach(function (th) {
      var key = th.getAttribute("data-sort");
      th.setAttribute("aria-sort", key === sort.key ? (sort.dir === "asc" ? "ascending" : "descending") : "none");
    });
    els.summary.textContent = H.fmtNumber(shown.length) + " of " + H.fmtNumber(rows.length) + " programs shown.";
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
  ["status", "coach", "w"].forEach(function (name) { filters[name].addEventListener("change", render); });
  els.clear.addEventListener("click", function () {
    Object.keys(filters).forEach(function (name) { filters[name].value = DEFAULTS[name]; });
    render();
  });

  function start(force) {
    els.loading.hidden = false;
    els.error.hidden = true;
    els.reload.disabled = true;
    H.load(app.getAttribute("data-user"), force, app.getAttribute("data-version")).then(function (data) {
      var ids = {};
      data.workouts.forEach(function (w) { if (w.programId) ids[w.programId] = true; });
      var list = Object.keys(ids);
      var lookup = list.length
        ? H.getJson("/api/programs?ids=" + encodeURIComponent(list.join(","))).then(function (r) { return r.programs || {}; })
        : Promise.resolve({});
      return lookup.then(function (programs) {
        rows = buildRows(data, programs);
        var pending = filters.coach.value;
        var coaches = {};
        rows.forEach(function (r) { if (r.coach) coaches[r.coach] = true; });
        while (filters.coach.options.length > 1) filters.coach.remove(1);
        Object.keys(coaches).sort().forEach(function (name) {
          var option = document.createElement("option");
          option.value = option.textContent = name;
          filters.coach.appendChild(option);
        });
        filters.coach.value = pending;
        els.body.hidden = false;
        render();
      });
    }).catch(function (error) {
      els.error.textContent = error.message;
      els.error.hidden = false;
      if (!rows.length) els.summary.textContent = "We couldn't load your programs.";
    }).finally(function () {
      els.loading.hidden = true;
      els.reload.disabled = false;
    });
  }

  els.reload.addEventListener("click", function () { start(true); });
  readUrl();
  start(false);
})();

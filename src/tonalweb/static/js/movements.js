// Movement history table: one row per movement, sortable by any column and filterable.
(function () {
  "use strict";

  var H = window.TonalWebHistory;
  var app = document.getElementById("movements-app");
  if (!app || !H) return;

  var userId = app.getAttribute("data-user");
  var dataVersion = app.getAttribute("data-version");
  var els = {
    summary: document.getElementById("history-summary"),
    loading: document.getElementById("history-loading"),
    error: document.getElementById("history-error"),
    wrap: document.getElementById("table-wrap"),
    table: document.getElementById("movements-table"),
    body: document.querySelector("#movements-table tbody"),
    empty: document.getElementById("table-empty"),
    reload: document.getElementById("reload-history"),
    exportButton: document.getElementById("export-history"),
    exportInfo: document.getElementById("export-info"),
    exportDialog: document.getElementById("export-dialog"),
    clear: document.getElementById("f-clear")
  };
  var filters = {
    q: document.getElementById("f-search"),
    w: document.getElementById("f-window"),
    body: document.getElementById("f-body"),
    pp: document.getElementById("f-pushpull"),
    arm: document.getElementById("f-arm"),
    muscle: document.getElementById("f-muscle"),
    acc: document.getElementById("f-accessory"),
    scope: document.getElementById("f-scope")
  };
  var DEFAULTS = { q: "", w: "all", body: "", pp: "", arm: "", muscle: "", acc: "", scope: "done" };
  var TEXT_COLUMNS = { name: true, bodyRegion: true, pushPull: true, armAngle: true, muscles: true };

  var data = null;
  var libraryCounts = {};
  var sort = { key: "count", dir: "desc" };

  // ---- URL state, so the back button from a movement page keeps your filters ----

  function readUrl() {
    var params = new URLSearchParams(window.location.search);
    Object.keys(filters).forEach(function (name) {
      if (params.has(name)) filters[name].value = params.get(name);
    });
    if (params.has("sort")) sort.key = params.get("sort");
    if (params.get("dir") === "asc" || params.get("dir") === "desc") sort.dir = params.get("dir");
  }

  function writeUrl() {
    var params = new URLSearchParams();
    Object.keys(filters).forEach(function (name) {
      var value = filters[name].value;
      if (value && value !== DEFAULTS[name]) params.set(name, value);
    });
    if (sort.key !== "count" || sort.dir !== "desc") { params.set("sort", sort.key); params.set("dir", sort.dir); }
    var query = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (query ? "?" + query : ""));
  }

  // ---- Filter options come from the data itself ----

  function fillSelect(select, values) {
    var current = select.value;
    while (select.options.length > 1) select.remove(1);
    values.forEach(function (value) {
      var option = document.createElement("option");
      option.value = value;
      option.textContent = value;
      select.appendChild(option);
    });
    select.value = values.indexOf(current) >= 0 ? current : "";
  }

  function uniqueSorted(list) {
    var seen = {};
    list.forEach(function (v) { if (v) seen[v] = true; });
    return Object.keys(seen).sort(function (a, b) { return a.localeCompare(b); });
  }

  function populateOptions() {
    var pending = new URLSearchParams(window.location.search);
    var ms = data.movements;
    fillSelect(filters.body, uniqueSorted(ms.map(function (m) { return m.bodyRegion; })));
    fillSelect(filters.pp, uniqueSorted(ms.map(function (m) { return m.pushPull; })));
    fillSelect(filters.arm, uniqueSorted(ms.map(function (m) { return m.armAngle; })));
    fillSelect(filters.acc, uniqueSorted(ms.map(function (m) { return m.accessory; })));
    fillSelect(filters.muscle, uniqueSorted([].concat.apply([], ms.map(function (m) { return m.muscleGroups; }))));
    // Re-apply values from the URL now that their options exist.
    ["body", "pp", "arm", "muscle", "acc"].forEach(function (name) {
      if (pending.has(name)) filters[name].value = pending.get(name);
    });
  }

  // ---- Rows ----

  function summarize(movement, start) {
    var cols = data.sessionColumns;
    var iDate = cols.indexOf("date"), iVol = cols.indexOf("volume"), i1rm = cols.indexOf("best1rm"), iRec = cols.indexOf("recovery");
    var row = {
      id: movement.id, name: movement.name, unlisted: movement.unlisted, bodyRegion: movement.bodyRegion, pushPull: movement.pushPull,
      armAngle: movement.armAngle, muscles: movement.muscleGroups.join(", "), movement: movement,
      count: 0, volume: 0, max1rm: 0, last1rm: null, last1rmDate: null, lastDate: null,
      library: libraryCounts[movement.id] ? libraryCounts[movement.id].workouts : null
    };
    // Last 1RM is from the latest session that has a real one: recovery mode is light on purpose, and a skipped movement,
    // or one with only warm-ups or drop sets, has none.
    movement.sessions.forEach(function (s) {
      if (start && s[iDate] < start) return;
      row.count += 1;
      row.volume += s[iVol] || 0;
      row.max1rm = Math.max(row.max1rm, s[i1rm] || 0);
      if (!row.lastDate || s[iDate] >= row.lastDate) row.lastDate = s[iDate];
      if (s[i1rm] > 0 && !s[iRec] && (!row.last1rmDate || s[iDate] >= row.last1rmDate)) {
        row.last1rm = s[i1rm];
        row.last1rmDate = s[iDate];
      }
    });
    if (!row.count || movement.noWeight || movement.timed) { row.volume = null; row.max1rm = null; row.last1rm = null; }
    return row;
  }

  function matches(row) {
    var m = row.movement;
    if (filters.scope.value === "done" && !row.count) return false;
    if (filters.body.value && m.bodyRegion !== filters.body.value) return false;
    if (filters.pp.value && m.pushPull !== filters.pp.value) return false;
    if (filters.arm.value && m.armAngle !== filters.arm.value) return false;
    if (filters.acc.value && m.accessory !== filters.acc.value) return false;
    if (filters.muscle.value && m.muscleGroups.indexOf(filters.muscle.value) < 0) return false;
    var q = filters.q.value.trim().toLowerCase();
    if (q) {
      var haystack = [m.name, m.bodyRegion, m.pushPull, m.family, m.accessory, row.muscles].join(" ").toLowerCase();
      if (q.split(/\s+/).some(function (word) { return haystack.indexOf(word) < 0; })) return false;
    }
    return true;
  }

  function compare(a, b) {
    var x = a[sort.key], y = b[sort.key];
    var xEmpty = x === null || x === undefined || x === "", yEmpty = y === null || y === undefined || y === "";
    if (xEmpty && yEmpty) return a.name.localeCompare(b.name);
    if (xEmpty) return 1;  // blanks always sink to the bottom
    if (yEmpty) return -1;
    var result = typeof x === "string" ? x.localeCompare(y) : x - y;
    if (result === 0) return a.name.localeCompare(b.name);
    return sort.dir === "asc" ? result : -result;
  }

  function cell(tr, text, className) {
    var td = document.createElement("td");
    td.textContent = text;
    if (className) td.className = className;
    tr.appendChild(td);
    return td;
  }

  function lastCell(tr, row) {
    var td = cell(tr, row.last1rm === null || !row.count ? "—" : H.fmtNumber(row.last1rm, 1), "col-num");
    if (row.last1rm !== null && row.last1rmDate !== row.lastDate) td.title = "From " + H.fmtDate(row.last1rmDate);
    if (row.count && row.max1rm > 0 && row.last1rm !== null) {
      var badge = document.createElement("span");
      var pct = Math.round(((row.max1rm - row.last1rm) / row.max1rm) * 100);
      if (pct <= 0) { badge.className = "delta delta-pr"; badge.textContent = "PR"; }
      else { badge.className = "delta"; badge.textContent = "−" + pct + "%"; }
      td.appendChild(document.createTextNode(" "));
      td.appendChild(badge);
    }
  }

  // Library workouts that use the movement; the link opens the library with it picked in "Has movements".
  function libraryCell(tr, row) {
    var td = cell(tr, "", "col-num");
    var counts = libraryCounts[row.id];
    if (!counts) { td.textContent = "—"; return; }
    var link = document.createElement("a");
    link.href = "/library?m=" + encodeURIComponent(row.id);
    link.textContent = H.fmtNumber(counts.workouts);
    link.title = H.fmtNumber(counts.workouts) + (counts.workouts === 1 ? " workout" : " workouts") +
      (counts.programs ? ", in " + H.fmtNumber(counts.programs) + (counts.programs === 1 ? " program" : " programs") : "") +
      " · open in the library";
    td.appendChild(link);
  }

  function shownRows(start) {
    return data.movements.map(function (m) { return summarize(m, start); }).filter(matches).sort(compare);
  }

  function render() {
    if (!data) return;
    var rows = shownRows(H.windowStart(filters.w.value));
    els.exportButton.disabled = !rows.length;

    var fragment = document.createDocumentFragment();
    rows.forEach(function (row) {
      var tr = document.createElement("tr");
      tr.className = "row-link";
      tr.setAttribute("data-href", "/movements/" + encodeURIComponent(row.id));
      var nameCell = document.createElement("td");
      nameCell.className = "col-name";
      var link = document.createElement("a");
      link.href = "/movements/" + encodeURIComponent(row.id);
      if (row.unlisted) link.setAttribute("data-no-add", "");
      link.textContent = row.name;
      nameCell.appendChild(link);
      tr.appendChild(nameCell);
      cell(tr, row.bodyRegion || "—");
      cell(tr, row.pushPull || "—");
      cell(tr, row.armAngle || "—");
      cell(tr, row.muscles || "—", "col-wide muted");
      cell(tr, row.count ? H.fmtNumber(row.count) : "—", "col-num");
      cell(tr, H.fmtNumber(row.volume), "col-num");
      cell(tr, row.max1rm ? H.fmtNumber(row.max1rm, 1) : "—", "col-num");
      lastCell(tr, row);
      cell(tr, row.lastDate ? H.fmtDate(row.lastDate) : "—", "col-num");
      libraryCell(tr, row);
      fragment.appendChild(tr);
    });
    els.body.replaceChildren(fragment);
    els.empty.hidden = rows.length > 0;

    els.table.querySelectorAll("th[data-sort]").forEach(function (th) {
      var key = th.getAttribute("data-sort");
      th.setAttribute("aria-sort", key === sort.key ? (sort.dir === "asc" ? "ascending" : "descending") : "none");
    });

    var noun = filters.scope.value === "done" ? "movements" : "movements in the library";
    els.summary.textContent = H.fmtNumber(rows.length) + " " + noun + " shown · " +
      H.fmtNumber(data.workoutCount) + " workouts from " + H.fmtDate(data.firstDate) + " to " + H.fmtDate(data.lastDate) + ".";
    writeUrl();
  }

  // ---- Wiring ----

  function setupHeaders() {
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
  }

  els.body.addEventListener("click", function (event) {
    if (event.target.closest("a")) return;
    var tr = event.target.closest("tr[data-href]");
    if (!tr) return;
    if (event.metaKey || event.ctrlKey) window.open(tr.getAttribute("data-href"), "_blank");
    else window.location.href = tr.getAttribute("data-href");
  });

  var searchTimer = null;
  filters.q.addEventListener("input", function () { clearTimeout(searchTimer); searchTimer = setTimeout(render, 120); });
  Object.keys(filters).forEach(function (name) {
    if (name !== "q") filters[name].addEventListener("change", render);
  });
  els.clear.addEventListener("click", function () {
    Object.keys(filters).forEach(function (name) { filters[name].value = DEFAULTS[name]; });
    render();
  });

  // The counts come from Tonal Planner's saved copy of the library (no Tonal calls), so one fetch per page is enough.
  function loadLibraryCounts() {
    fetch("/api/library-movement-counts", { credentials: "same-origin" }).then(function (response) {
      return response.ok ? response.json() : null;
    }).then(function (body) {
      if (body && body.counts) { libraryCounts = body.counts; render(); }
    }).catch(function () { /* the column just stays blank */ });
  }

  function start(force) {
    els.loading.hidden = false;
    els.error.hidden = true;
    els.reload.disabled = true;
    if (data) els.wrap.classList.add("is-refreshing");
    H.load(userId, force, dataVersion).then(function (result) {
      data = result;
      populateOptions();
      els.wrap.hidden = false;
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
    if (!data) return;
    var from = H.windowStart(filters.w.value);
    window.TonalWebExport.movements(data, shownRows(from).map(function (row) { return row.movement; }), from);
  });
  els.exportInfo.addEventListener("click", function () { if (!els.exportDialog.open) els.exportDialog.showModal(); });
  els.exportDialog.addEventListener("click", function (event) {
    if (event.target === els.exportDialog || event.target.closest("[data-close]")) els.exportDialog.close();
  });
  setupHeaders();
  readUrl();
  loadLibraryCounts();
  start(false);
})();

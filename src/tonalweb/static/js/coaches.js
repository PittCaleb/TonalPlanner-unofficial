// Coaches table: one row per coach you've trained with, sortable, with totals for each.
(function () {
  "use strict";

  var H = window.TonalWebHistory;
  var app = document.getElementById("coaches-app");
  if (!app || !H) return;

  var userId = app.getAttribute("data-user");
  var dataVersion = app.getAttribute("data-version");
  var els = {
    summary: document.getElementById("history-summary"),
    loading: document.getElementById("history-loading"),
    error: document.getElementById("history-error"),
    body: document.getElementById("coaches-body"),
    kpis: document.getElementById("coach-kpis"),
    table: document.getElementById("coaches-table"),
    rows: document.querySelector("#coaches-table tbody"),
    empty: document.getElementById("table-empty"),
    note: document.getElementById("uncoached-note"),
    reload: document.getElementById("reload-history")
  };
  var filters = { q: document.getElementById("f-search"), w: document.getElementById("f-window") };
  var TEXT_COLUMNS = { name: true, style: true };

  var data = null;
  var directory = {};
  var sort = { key: "workouts", dir: "desc" };

  function readUrl() {
    var params = new URLSearchParams(window.location.search);
    if (params.has("q")) filters.q.value = params.get("q");
    if (params.has("w")) filters.w.value = params.get("w");
    if (params.has("sort")) sort.key = params.get("sort");
    if (params.get("dir") === "asc" || params.get("dir") === "desc") sort.dir = params.get("dir");
  }

  function writeUrl() {
    var params = new URLSearchParams();
    if (filters.q.value) params.set("q", filters.q.value);
    if (filters.w.value !== "all") params.set("w", filters.w.value);
    if (sort.key !== "workouts" || sort.dir !== "desc") { params.set("sort", sort.key); params.set("dir", sort.dir); }
    var query = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (query ? "?" + query : ""));
  }

  // Groups the workouts in the chosen window by coach.
  function coachRows() {
    var start = H.windowStart(filters.w.value);
    var byCoach = {};
    var coached = 0, total = 0;
    data.workouts.forEach(function (w) {
      if (start && w.date < start) return;
      total += 1;
      if (!w.coachId) return;
      coached += 1;
      var row = byCoach[w.coachId];
      if (!row) {
        var info = directory[w.coachId] || {};
        row = byCoach[w.coachId] = {
          id: w.coachId, name: info.name || w.coach || "Coach", style: info.trainingStyle || "",
          guest: info.guest, active: info.active !== false,
          workouts: 0, seconds: 0, volume: 0, prs: 0, first: w.date, last: w.date, programSet: {}
        };
      }
      row.workouts += 1;
      row.seconds += w.duration || 0;
      row.volume += w.volume || 0;
      row.prs += w.prs.length;
      if (w.date < row.first) row.first = w.date;
      if (w.date > row.last) row.last = w.date;
      if (w.program) row.programSet[w.program] = true;
    });
    var rows = Object.keys(byCoach).map(function (id) {
      var row = byCoach[id];
      row.programNames = Object.keys(row.programSet).sort();
      row.programs = row.programNames.length;
      row.share = coached ? row.workouts / coached : 0;
      row.search = [row.name, row.style].concat(row.programNames).join(" ").toLowerCase();
      return row;
    });
    return { rows: rows, coached: coached, total: total };
  }

  function matches(row) {
    var q = filters.q.value.trim().toLowerCase();
    return !q || q.split(/\s+/).every(function (word) { return row.search.indexOf(word) >= 0; });
  }

  function compare(a, b) {
    var x = a[sort.key], y = b[sort.key];
    var result = typeof x === "string" ? x.localeCompare(y) : x - y;
    if (result === 0) return b.workouts - a.workouts;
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

  // A thin bar for a coach's share, scaled to the biggest share so differences show.
  function shareBar(share, maxShare) {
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
    var fill = document.createElementNS(svg.namespaceURI, "rect");
    fill.setAttribute("width", String(Math.max(2, (share / (maxShare || 1)) * 100)));
    fill.setAttribute("height", "8"); fill.setAttribute("rx", "4");
    fill.setAttribute("class", "split-fill");
    svg.appendChild(track); svg.appendChild(fill);
    var label = document.createElement("span");
    label.className = "share-value";
    label.textContent = Math.round(share * 100) + "%";
    wrap.appendChild(svg); wrap.appendChild(label);
    return wrap;
  }

  function render() {
    var grouped = coachRows();
    var all = grouped.rows;
    var rows = all.filter(matches).sort(compare);
    var maxShare = Math.max.apply(null, all.map(function (r) { return r.share; }).concat([0]));

    var top = all.slice().sort(function (a, b) { return b.workouts - a.workouts; })[0];
    var programs = {};
    all.forEach(function (r) { r.programNames.forEach(function (p) { programs[p] = true; }); });
    els.kpis.replaceChildren(
      kpi("Coaches", H.fmtNumber(all.length), ""),
      kpi("Coached workouts", H.fmtNumber(grouped.coached),
        grouped.total ? Math.round((grouped.coached / grouped.total) * 100) + "% of your workouts" : ""),
      kpi("Most trained with", top ? top.name : "—", top ? H.fmtNumber(top.workouts) + " workouts" : ""),
      kpi("Programs", H.fmtNumber(Object.keys(programs).length), "with " + H.fmtNumber(all.filter(function (r) { return r.programs; }).length) + " coaches")
    );

    els.rows.replaceChildren();
    rows.forEach(function (row) {
      var tr = document.createElement("tr");
      tr.className = "row-link";
      tr.setAttribute("data-href", "/coaches/" + encodeURIComponent(row.id));
      var name = document.createElement("a");
      name.href = tr.getAttribute("data-href");
      name.textContent = row.name;
      var nameCell = cell(tr, name);
      if (row.guest || !row.active) {
        var tag = document.createElement("span");
        tag.className = "tag-inline";
        tag.textContent = row.guest ? "Guest" : "No longer on Tonal";
        nameCell.appendChild(tag);
      }
      cell(tr, row.style || "—", "muted");
      cell(tr, H.fmtNumber(row.workouts), "col-num");
      cell(tr, shareBar(row.share, maxShare));
      var programsCell = cell(tr, row.programs ? H.fmtNumber(row.programs) : "—", "col-num");
      if (row.programs) programsCell.title = row.programNames.join("\n");
      cell(tr, H.fmtDuration(row.seconds), "col-num");
      cell(tr, H.fmtNumber(row.volume), "col-num");
      cell(tr, row.prs ? H.fmtNumber(row.prs) : "—", "col-num");
      cell(tr, H.fmtDate(row.first), "col-num col-date");
      cell(tr, H.fmtDate(row.last), "col-num col-date");
      els.rows.appendChild(tr);
    });
    els.empty.hidden = rows.length > 0;

    els.table.querySelectorAll("th[data-sort]").forEach(function (th) {
      var key = th.getAttribute("data-sort");
      th.setAttribute("aria-sort", key === sort.key ? (sort.dir === "asc" ? "ascending" : "descending") : "none");
    });
    els.summary.textContent = H.fmtNumber(rows.length) + " of " + H.fmtNumber(all.length) + " coaches shown, across " +
      H.fmtNumber(grouped.coached) + " coached workouts.";
    var uncoached = grouped.total - grouped.coached;
    els.note.textContent = uncoached
      ? H.fmtNumber(uncoached) + " other workouts had no coach: your custom workouts, free lifts and Daily Lifts."
      : "";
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
  filters.w.addEventListener("change", render);

  function start(force) {
    els.loading.hidden = false;
    els.error.hidden = true;
    els.reload.disabled = true;
    Promise.all([
      H.load(userId, force, dataVersion),
      H.getJson("/api/coaches").then(function (r) { return r.coaches || {}; }).catch(function () { return {}; })
    ]).then(function (results) {
      data = results[0];
      directory = results[1];
      els.body.hidden = false;
      render();
    }).catch(function (error) {
      els.error.textContent = error.message;
      els.error.hidden = false;
      if (!data) els.summary.textContent = "We couldn't load your history.";
    }).finally(function () {
      els.loading.hidden = true;
      els.reload.disabled = false;
    });
  }

  els.reload.addEventListener("click", function () { start(true); });
  readUrl();
  start(false);
})();

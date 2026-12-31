// Muscle balance: how your training is spread across Tonal's muscle groups, the opposing pairs coaches watch,
// muscles you haven't trained lately, and each muscle's share month by month. Built entirely from the
// workout history this tab already keeps, so it makes no extra requests to Tonal.
(function () {
  "use strict";

  var app = document.getElementById("balance-app");
  if (!app) return;
  var H = window.TonalWebHistory;

  var DAY = 86400000;
  var NEGLECT_DAYS = 14;
  // Tonal's muscle groups, top to bottom; any it adds later go at the end.
  var ORDER = ["Chest", "Back", "Shoulders", "Biceps", "Triceps", "Forearms", "Abs", "Obliques", "Glutes", "Quads",
    "Hamstrings", "Calves"];
  var PAIRS = [
    { label: "Push vs pull", kind: "pushPull", a: "Push", b: "Pull" },
    { label: "Upper vs lower body", kind: "region", a: "UPPER BODY", b: "LOWER BODY", aName: "Upper", bName: "Lower" },
    { label: "Chest vs back", kind: "muscle", a: "Chest", b: "Back" },
    { label: "Quads vs hamstrings", kind: "muscle", a: "Quads", b: "Hamstrings" },
    { label: "Biceps vs triceps", kind: "muscle", a: "Biceps", b: "Triceps" }
  ];
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  var els = {
    summary: document.getElementById("balance-summary"),
    loading: document.getElementById("balance-loading"),
    error: document.getElementById("balance-error"),
    body: document.getElementById("balance-body"),
    reload: document.getElementById("reload-history"),
    ranges: document.getElementById("balance-ranges"),
    metrics: document.getElementById("balance-metrics"),
    span: document.getElementById("balance-span"),
    shareNote: document.getElementById("muscle-note"),
    shares: document.getElementById("muscle-list"),
    pairs: document.getElementById("pair-list"),
    neglect: document.getElementById("neglect-list"),
    monthNote: document.getElementById("month-note"),
    months: document.getElementById("month-grid")
  };

  var state = { records: [], muscles: [], last: {}, range: "90", by: "sets" };

  // ---- Helpers ----

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }
  function fmt(n) { return H.fmtNumber(n); }
  function pct(part, whole) { return whole ? Math.round(part / whole * 100) + "%" : "\u2014"; }
  function unit() { return state.by === "sets" ? "sets" : "lbs"; }
  function value(r) { return state.by === "sets" ? r.sets : r.volume; }
  function today() { return H.windowStart(1); }
  function daysSince(iso) {
    if (!iso) return null;
    return Math.round((Date.parse(today() + "T00:00:00Z") - Date.parse(iso + "T00:00:00Z")) / DAY);
  }
  // The Movements page, filtered: by muscle, push/pull ("pp") or body region ("body").
  function movementsLink(muscle, filter) {
    return "/movements?" + new URLSearchParams([[filter || "muscle", muscle], ["scope", "all"]]).toString();
  }

  // ---- Data: one record per movement per workout, with its working sets and volume ----

  function build(history) {
    var cols = {};
    (history.sessionColumns || []).forEach(function (name, i) { cols[name] = i; });
    var records = [], seen = {}, last = {};
    (history.movements || []).forEach(function (m) {
      (m.muscleGroups || []).forEach(function (g) { seen[g] = true; });
      if (!m.muscleGroups || !m.muscleGroups.length) return; // rests and untagged moves train nothing we can name
      m.sessions.forEach(function (s) {
        var list = s[cols.setList] || [];
        var sets = list.filter(function (x) { return (x[2] || []).indexOf("W") < 0 && x[0] > 0; }).length;
        if (!sets && !s[cols.volume] && !list.some(H.setDone)) return; // timed sets have no reps, but were done
        var date = s[cols.date];
        records.push({ date: date, month: date.slice(0, 7), muscles: m.muscleGroups, region: m.bodyRegion,
          pushPull: m.pushPull, sets: sets, volume: s[cols.volume] || 0 });
        m.muscleGroups.forEach(function (g) { if (!last[g] || date > last[g]) last[g] = date; });
      });
    });
    var muscles = ORDER.filter(function (g) { return seen[g]; })
      .concat(Object.keys(seen).filter(function (g) { return ORDER.indexOf(g) < 0; }).sort());
    return { records: records, muscles: muscles, last: last };
  }

  function inRange() {
    var start = H.windowStart(state.range);
    return state.records.filter(function (r) { return !start || r.date >= start; });
  }

  function totals(records) {
    var byMuscle = {}, byPushPull = {}, byRegion = {}, all = 0, raw = 0;
    state.muscles.forEach(function (g) { byMuscle[g] = 0; });
    records.forEach(function (r) {
      var v = value(r);
      raw += v;
      r.muscles.forEach(function (g) { byMuscle[g] = (byMuscle[g] || 0) + v; all += v; });
      if (r.pushPull) byPushPull[r.pushPull] = (byPushPull[r.pushPull] || 0) + v;
      if (r.region) byRegion[r.region] = (byRegion[r.region] || 0) + v;
    });
    return { muscle: byMuscle, pushPull: byPushPull, region: byRegion, all: all, raw: raw };
  }

  // ---- URL ----

  function readUrl() {
    var params = new URLSearchParams(window.location.search);
    var r = params.get("range"), by = params.get("by");
    if (r && /^(30|90|365|all)$/.test(r)) state.range = r;
    if (by === "volume") state.by = "volume";
  }
  function writeUrl() {
    var params = new URLSearchParams(window.location.search);
    if (state.range !== "90") params.set("range", state.range); else params.delete("range");
    if (state.by !== "sets") params.set("by", state.by); else params.delete("by");
    var q = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (q ? "?" + q : "") + window.location.hash);
  }

  // ---- Shares ----

  function drawShares(t, records) {
    els.shares.replaceChildren();
    var rows = state.muscles.map(function (g) { return { name: g, v: t.muscle[g] || 0 }; })
      .sort(function (a, b) { return b.v - a.v || a.name.localeCompare(b.name); });
    var max = rows.length ? rows[0].v || 1 : 1;
    rows.forEach(function (row) {
      var a = el("a", "muscle-row" + (row.v ? "" : " muscle-none"));
      a.href = movementsLink(row.name);
      a.title = "Movements that train " + row.name;
      a.appendChild(el("span", "muscle-name", row.name));
      var bar = el("span", "muscle-bar");
      var fill = el("span", "muscle-fill");
      fill.style.width = Math.max(row.v ? 1 : 0, row.v / max * 100).toFixed(1) + "%";
      bar.appendChild(fill);
      a.appendChild(bar);
      a.appendChild(el("b", "muscle-pct", pct(row.v, t.all)));
      a.appendChild(el("span", "muscle-count", fmt(row.v) + " " + unit()));
      var ago = daysSince(state.last[row.name]);
      a.appendChild(el("span", "muscle-last", ago === null ? "never" : ago === 0 ? "today" : ago + "d ago"));
      els.shares.appendChild(a);
    });
    els.shareNote.textContent = "Share of " + (state.by === "sets" ? "working sets" : "volume") + " per muscle, from " +
      records.length.toLocaleString() + " movement sessions. The last column is when you last trained it.";
  }

  // ---- Balance pairs ----

  function drawPairs(t) {
    els.pairs.replaceChildren();
    PAIRS.forEach(function (p) {
      var source = p.kind === "muscle" ? t.muscle : p.kind === "region" ? t.region : t.pushPull;
      var a = source[p.a] || 0, b = source[p.b] || 0, sum = a + b;
      var row = el("div", "pair-row");
      var head = el("div", "pair-head");
      head.appendChild(el("span", "pair-label", p.label));
      var share = sum ? Math.max(a, b) / sum : 0;
      var status = !sum ? ["No data", "none"] : share <= 0.55 ? ["Even", "even"] : share <= 0.6 ? ["Leaning", "lean"] : ["Lopsided", "lop"];
      head.appendChild(el("span", "pair-tag pair-" + status[1], status[0]));
      row.appendChild(head);
      var bar = el("div", "pair-bar");
      var left = el("span", "pair-a"), right = el("span", "pair-b");
      left.style.width = (sum ? a / sum * 100 : 50).toFixed(1) + "%";
      right.style.width = (sum ? b / sum * 100 : 50).toFixed(1) + "%";
      bar.appendChild(left); bar.appendChild(right);
      row.appendChild(bar);
      // Each side's name opens Movements filtered to it.
      var filter = p.kind === "muscle" ? "muscle" : p.kind === "region" ? "body" : "pp";
      function side(key, name) {
        var link = el("a", "pair-link", name);
        link.href = movementsLink(key, filter);
        link.title = "Movements: " + name + (p.kind === "muscle" ? "" : p.kind === "region" ? " body" : "");
        return link;
      }
      var foot = el("div", "pair-foot");
      var footA = el("span");
      footA.appendChild(side(p.a, p.aName || p.a));
      footA.appendChild(document.createTextNode(" " + pct(a, sum) + " \u00b7 " + fmt(a)));
      var footB = el("span");
      footB.appendChild(document.createTextNode(fmt(b) + " \u00b7 " + pct(b, sum) + " "));
      footB.appendChild(side(p.b, p.bName || p.b));
      foot.appendChild(footA);
      foot.appendChild(footB);
      row.appendChild(foot);
      els.pairs.appendChild(row);
    });
  }

  // ---- Not trained lately (always measured from today) ----

  function drawNeglect() {
    els.neglect.replaceChildren();
    var rows = state.muscles.map(function (g) { return { name: g, ago: daysSince(state.last[g]) }; })
      .filter(function (r) { return r.ago === null || r.ago > NEGLECT_DAYS; })
      .sort(function (a, b) { return (b.ago === null ? 1e9 : b.ago) - (a.ago === null ? 1e9 : a.ago); });
    if (!rows.length) {
      els.neglect.appendChild(el("p", "muted neglect-ok", "Every muscle got work in the past " + NEGLECT_DAYS + " days."));
      return;
    }
    rows.forEach(function (r) {
      var a = el("a", "neglect-row");
      a.href = movementsLink(r.name);
      a.appendChild(el("b", null, r.name));
      a.appendChild(el("span", null, r.ago === null ? "never trained" : r.ago + " days ago \u00b7 " + H.fmtDate(state.last[r.name])));
      els.neglect.appendChild(a);
    });
  }

  // ---- Month by month ----

  function monthsToShow() {
    var start = H.windowStart(state.range);
    var now = today().slice(0, 7);
    var first = state.records.reduce(function (m, r) { return !m || r.month < m ? r.month : m; }, "");
    var from = start ? start.slice(0, 7) : first;
    // Short ranges still show six months, so there's something to compare.
    var six = new Date(); six.setDate(1); six.setMonth(six.getMonth() - 5);
    var sixKey = six.getFullYear() + "-" + String(six.getMonth() + 1).padStart(2, "0");
    if (!from || from > sixKey) from = sixKey;
    if (first && from < first) from = first;
    var out = [], y = +from.slice(0, 4), m = +from.slice(5, 7);
    while (true) {
      var key = y + "-" + String(m).padStart(2, "0");
      out.push(key);
      if (key >= now) break;
      m++; if (m > 12) { m = 1; y++; }
    }
    return out;
  }

  function drawMonths() {
    var months = monthsToShow();
    var per = {};
    months.forEach(function (k) { per[k] = { all: 0, raw: 0, muscle: {} }; });
    state.records.forEach(function (r) {
      var cell = per[r.month];
      if (!cell) return;
      var v = value(r);
      cell.raw += v;
      r.muscles.forEach(function (g) { cell.muscle[g] = (cell.muscle[g] || 0) + v; cell.all += v; });
    });
    var maxShare = 0;
    months.forEach(function (k) {
      state.muscles.forEach(function (g) { if (per[k].all) maxShare = Math.max(maxShare, (per[k].muscle[g] || 0) / per[k].all); });
    });
    var wide = months.length > 14;
    var table = els.months;
    table.replaceChildren();
    table.classList.toggle("month-grid-wide", wide);
    var thead = el("thead"), hr = el("tr");
    hr.appendChild(el("th", "month-corner", "Muscle"));
    months.forEach(function (k, i) {
      var mo = +k.slice(5, 7) - 1;
      // Wide grids label only each January (and the first month, unless a January follows within three).
      var year = mo === 0 || (i === 0 && mo < 9);
      var label = wide ? (year ? "\u2019" + k.slice(2, 4) : "") : MONTHS[mo] + (mo === 0 || i === 0 ? " \u2019" + k.slice(2, 4) : "");
      var th = el("th", "month-head" + (mo === 0 ? " month-jan" : ""), label);
      th.title = MONTHS[mo] + " " + k.slice(0, 4);
      hr.appendChild(th);
    });
    thead.appendChild(hr);
    table.appendChild(thead);
    var tbody = el("tbody");
    state.muscles.forEach(function (g) {
      var tr = el("tr");
      tr.appendChild(el("th", "month-muscle", g));
      months.forEach(function (k) {
        var c = per[k], v = c.muscle[g] || 0, share = c.all ? v / c.all : 0;
        var td = el("td", "month-cell" + (c.all ? "" : " month-empty"), !wide && c.all ? Math.round(share * 100) + "%" : "");
        if (c.all) td.style.backgroundColor = "rgba(200, 240, 49, " + (0.06 + 0.8 * (maxShare ? share / maxShare : 0)).toFixed(3) + ")";
        if (share / (maxShare || 1) > 0.55) td.classList.add("month-dark");
        td.title = g + ", " + MONTHS[+k.slice(5, 7) - 1] + " " + k.slice(0, 4) + ": " +
          (c.all ? Math.round(share * 100) + "% \u00b7 " + fmt(v) + " " + unit() : "no workouts");
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    var total = el("tr", "month-total");
    total.appendChild(el("th", "month-muscle", state.by === "sets" ? "Working sets" : "Lbs lifted"));
    months.forEach(function (k) {
      var td = el("td", "month-cell", per[k].raw ? (wide ? "" : shortNum(per[k].raw)) : "");
      td.title = fmt(per[k].raw) + (state.by === "sets" ? " working sets" : " lbs lifted");
      total.appendChild(td);
    });
    tbody.appendChild(total);
    table.appendChild(tbody);
    els.monthNote.textContent = "Each muscle's share of the month" + (wide ? "; hover a square for the number" : "") +
      ". Brighter means a bigger share. Months with no workouts are blank.";
  }

  function shortNum(v) {
    if (v >= 1e6) return (v / 1e6).toFixed(1) + "M";
    if (v >= 1e4) return Math.round(v / 1e3) + "k";
    return fmt(v);
  }

  // ---- Render ----

  function draw() {
    var records = inRange(), t = totals(records);
    var start = H.windowStart(state.range);
    els.span.textContent = (start ? H.fmtDate(start) : "All time") + " \u2013 " + H.fmtDate(today()) + " \u00b7 " +
      fmt(t.raw) + (state.by === "sets" ? " working sets" : " lbs lifted");
    Array.prototype.forEach.call(els.ranges.querySelectorAll("[data-range]"), function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-range") === state.range ? "true" : "false");
    });
    Array.prototype.forEach.call(els.metrics.querySelectorAll("[data-by]"), function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-by") === state.by ? "true" : "false");
    });
    drawShares(t, records);
    drawPairs(t);
    drawNeglect();
    drawMonths();
  }

  els.ranges.addEventListener("click", function (event) {
    var b = event.target.closest("[data-range]");
    if (!b) return;
    state.range = b.getAttribute("data-range");
    writeUrl(); draw();
  });
  els.metrics.addEventListener("click", function (event) {
    var b = event.target.closest("[data-by]");
    if (!b) return;
    state.by = b.getAttribute("data-by");
    writeUrl(); draw();
  });

  function start(force) {
    els.loading.hidden = false;
    els.error.hidden = true;
    els.reload.disabled = true;
    H.load(app.getAttribute("data-user"), force, app.getAttribute("data-version")).then(function (history) {
      var built = build(history);
      state.records = built.records; state.muscles = built.muscles; state.last = built.last;
      if (!state.records.length) {
        els.summary.textContent = "There are no strength movements in your Tonal history yet.";
        return;
      }
      var dates = state.records.map(function (r) { return r.date; }).sort();
      els.summary.textContent = "Every strength movement from " + H.fmtDate(dates[0]) + " to " + H.fmtDate(dates[dates.length - 1]) +
        ", read from Tonal and never kept on our server.";
      els.body.hidden = false;
      draw();
    }).catch(function (error) {
      els.summary.textContent = "";
      els.error.textContent = error.message;
      els.error.hidden = false;
    }).then(function () {
      els.loading.hidden = true;
      els.reload.disabled = false;
    });
  }

  els.reload.addEventListener("click", function () { start(true); });
  readUrl();
  start(false);
})();

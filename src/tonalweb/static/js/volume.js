// Total weight lifted: a running total of every workout's volume, with the range buttons and draggable strip
// of the Strength Score chart, a line at each milestone, and how long each milestone took. The line's shape
// comes from the workout history this tab already keeps; it is scaled to end at Tonal's own lifetime total
// so the milestones agree with the dashboard. The total and projection are one quick request, kept 15 minutes.
(function () {
  "use strict";

  var app = document.getElementById("volume-app");
  if (!app) return;
  var H = window.TonalWebHistory;

  var SVG = "http://www.w3.org/2000/svg";
  var DAY = 86400000;
  var CACHE_MS = 15 * 60 * 1000;
  var SMALL_STEP = 500000, BIG_STEP = 1000000, SMALL_UNTIL = 3000000;

  var els = {
    summary: document.getElementById("volume-summary"),
    loading: document.getElementById("volume-loading"),
    error: document.getElementById("volume-error"),
    body: document.getElementById("volume-body"),
    reload: document.getElementById("reload-history"),
    kpis: document.getElementById("volume-kpis"),
    next: document.getElementById("volume-next"),
    ranges: document.getElementById("volume-ranges"),
    span: document.getElementById("volume-span"),
    chart: document.getElementById("volume-chart"),
    brush: document.getElementById("volume-brush"),
    tooltip: document.getElementById("volume-tooltip"),
    intro: document.getElementById("milestone-intro"),
    table: document.querySelector("#milestone-table tbody"),
    note: document.getElementById("volume-note")
  };
  var wrap = els.chart.parentNode;

  var state = { entries: [], total: null, step: SMALL_STEP, milestones: [], next: null, preset: "all", from: 0, to: 0, hover: -1 };

  // ---- Formatting ----

  function fmt(n) { return H.fmtNumber(n); }
  function short(v) {
    function trim(x) { return String(Number(x.toFixed(2))); }
    if (v >= 1e6) return trim(v / 1e6) + "M";
    if (v >= 1e3) return trim(v / 1e3) + "k";
    return fmt(v);
  }
  function fmtDate(t, withYear) {
    var opts = { month: "short", day: "numeric", timeZone: "UTC" };
    if (withYear !== false) opts.year = "numeric";
    return new Date(t).toLocaleDateString("en-US", opts);
  }
  function plural(n, one, many) { return fmt(n) + " " + (n === 1 ? one : many); }
  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }
  function svgEl(tag, attrs, parent) {
    var node = document.createElementNS(SVG, tag);
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(node);
    return node;
  }
  function kpi(label, value, note) {
    var card = el("div", "kpi");
    card.appendChild(el("span", null, label));
    card.appendChild(el("b", null, value));
    if (note) card.appendChild(el("small", null, note));
    return card;
  }

  // Whole days, counted on the calendar, between two UTC-midnight-based times.
  function dayNumber(t) { return Math.floor(t / DAY); }
  function todayNumber() {
    var now = new Date();
    return dayNumber(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()));
  }

  // ---- Data ----

  function loadTotal(user, force) {
    var key = "tw-history:volume:" + user;
    if (!force) {
      try {
        var cached = JSON.parse(window.sessionStorage.getItem(key) || "null");
        if (cached && Date.now() - cached.at < CACHE_MS) return Promise.resolve(cached.data);
      } catch (e) { /* ignore a bad cache */ }
    }
    return fetch("/api/volume-total", { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (response) {
        if (response.status === 401) { window.location.href = "/login"; throw new Error("Your session ended."); }
        if (!response.ok) return null; // the chart still works from the history alone
        return response.json().then(function (data) {
          try { window.sessionStorage.setItem(key, JSON.stringify({ at: Date.now(), data: data })); } catch (e) { /* full */ }
          return data;
        });
      }, function () { return null; });
  }

  // One step for the whole history, set by where you are now: every 500k until your total passes 3 million,
  // then every million all the way back (no 500k milestones at all).
  function stepFor(total) { return total < SMALL_UNTIL ? SMALL_STEP : BIG_STEP; }
  function nextMilestone(value) { return (Math.floor(value / state.step) + 1) * state.step; }

  // Every workout with volume, oldest first, carrying the running total.
  function build(workouts, total) {
    var rows = workouts.filter(function (w) { return w.volume > 0 && w.date; }).map(function (w) {
      var hm = (w.time || "12:00").split(":");
      return { t: Date.parse(w.date + "T00:00:00Z") + (+hm[0] * 60 + +hm[1]) * 60000, vol: w.volume, id: w.id, name: w.name };
    }).filter(function (e) { return !isNaN(e.t); });
    rows.sort(function (a, b) { return a.t - b.t; });
    var sum = rows.reduce(function (a, e) { return a + e.vol; }, 0);
    // Tonal's lifetime total runs a fraction of a percent off the sum of its per-workout volumes; scaling the line
    // to end on it keeps the milestones in step with the dashboard. A big gap means something else, so it's left alone.
    var scale = total && sum && Math.abs(total / sum - 1) < 0.05 ? total / sum : 1;
    var cum = 0;
    rows.forEach(function (e, i) { cum += e.vol * scale; e.cum = cum; e.index = i; });
    return { entries: rows, sum: sum, scale: scale };
  }

  // The first workout at or past each milestone, with the days and workouts it took from the one before.
  function milestonesOf(entries) {
    var out = [];
    if (!entries.length) return out;
    var last = entries[entries.length - 1].cum, target = nextMilestone(0), prev = null, i = 0;
    var start = dayNumber(entries[0].t);
    while (target <= last) {
      while (entries[i].cum < target) i++;
      var e = entries[i];
      var fromDay = prev ? dayNumber(prev.entry.t) : start;
      var days = dayNumber(e.t) - fromDay;
      out.push({ target: target, entry: e, days: days, workouts: prev ? e.index - prev.entry.index : e.index + 1,
        lifted: e.cum - (prev ? prev.entry.cum : 0) });
      prev = out[out.length - 1];
      target = nextMilestone(target);
    }
    return out;
  }

  // The milestone in progress: days and workouts so far, plus the dashboard's projection when there is one.
  function inProgress(entries, milestones, prediction) {
    if (!entries.length) return null;
    var last = entries[entries.length - 1];
    var prev = milestones.length ? milestones[milestones.length - 1] : null;
    var since = prev ? prev.entry : null;
    var target = prediction && prediction.target ? prediction.target : nextMilestone(last.cum);
    var row = {
      target: target,
      from: prev ? prev.target : 0,
      soFar: todayNumber() - (since ? dayNumber(since.t) : dayNumber(entries[0].t)),
      workouts: since ? last.index - since.index : last.index + 1,
      lifted: last.cum - (since ? since.cum : 0),
      remaining: Math.max(0, target - last.cum)
    };
    if (prediction && prediction.date) {
      row.daysAway = prediction.days_away;
      row.date = Date.parse(prediction.date + "T00:00:00Z");
      row.moreWorkouts = prediction.more_workouts;
      row.perDay = prediction.volume_per_day;
      row.perWorkout = prediction.volume_per_workout;
      row.perWeek = prediction.workouts_per_week;
      row.window = prediction.days;
      row.remaining = prediction.remaining;
    } else if (prediction) {
      row.window = prediction.days;
    }
    return row;
  }

  // ---- URL ----

  function readUrl() {
    var r = new URLSearchParams(window.location.search).get("range");
    if (r && /^(30|90|365|all)$/.test(r)) state.preset = r;
  }
  function writeUrl() {
    var params = new URLSearchParams(window.location.search);
    if (state.preset && state.preset !== "all") params.set("range", state.preset); else params.delete("range");
    var q = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (q ? "?" + q : "") + window.location.hash);
  }

  function applyPreset(preset) {
    var e = state.entries, last = e[e.length - 1].t;
    state.preset = preset;
    state.to = last;
    state.from = preset === "all" ? e[0].t : Math.max(e[0].t, last - Number(preset) * DAY);
  }
  function inRange() { return state.entries.filter(function (e) { return e.t >= state.from && e.t <= state.to; }); }
  function rangeEndsNow() { return state.to >= state.entries[state.entries.length - 1].t; }

  // ---- Headline numbers ----

  function drawKpis() {
    var shown = inRange(), next = state.next, e = state.entries;
    var total = state.total != null ? state.total : e[e.length - 1].cum;
    // On the same scale as the line, so All time matches the total.
    var before = state.entries.filter(function (x) { return x.t < state.from; });
    var rangeVol = shown.length ? shown[shown.length - 1].cum - (before.length ? before[before.length - 1].cum : 0) : 0;
    els.kpis.replaceChildren(
      kpi("Total lifted (lbs)", fmt(total), plural(e.length, "lifting workout", "lifting workouts") + " since " + fmtDate(e[0].t)),
      kpi("This range (lbs)", fmt(rangeVol), shown.length ? plural(shown.length, "workout", "workouts") + " \u00b7 avg " +
        fmt(rangeVol / shown.length) + " each" : "No workouts in this range"),
      kpi("Recent pace (lbs per workout)", next.perWorkout ? fmt(next.perWorkout) : "\u2014", next.perWorkout ? "past " + next.window +
        " days \u00b7 " + next.perWeek + " workouts a week" : "no workouts in the past " + (next.window || 90) + " days")
    );
    var days = Math.round((state.to - state.from) / DAY);
    els.span.textContent = fmtDate(state.from) + " \u2013 " + fmtDate(state.to) + " \u00b7 " +
      plural(shown.length, "workout", "workouts") + " over " + plural(days, "day", "days");
    Array.prototype.forEach.call(els.ranges.querySelectorAll("[data-range]"), function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-range") === state.preset ? "true" : "false");
    });
  }

  // ---- Next milestone: the same card as the dashboard's, from the same projection ----

  function drawNext() {
    var next = state.next, e = state.entries;
    var total = state.total != null ? state.total : e[e.length - 1].cum;
    var when = el("div");
    when.appendChild(el("p", "section-kicker", "Next milestone \u00b7 " + fmt(next.target) + " lbs"));
    when.appendChild(el("p", "milestone-date", next.date ? new Date(next.date).toLocaleDateString("en-US",
      { month: "long", day: "numeric", year: "numeric", timeZone: "UTC" }) : "No prediction yet"));
    when.appendChild(el("p", "milestone-detail", (next.date ? (next.daysAway <= 1 ? "Any day now" : "In " +
      plural(next.daysAway, "day", "days")) + " \u00b7 " : "") + fmt(next.remaining) + " lbs to go" +
      (next.moreWorkouts ? ", about " + plural(next.moreWorkouts, "more workout", "more workouts") : "")));

    var floor = next.target - state.step;
    var done = ((total - floor) / state.step * 100).toFixed(1);
    var progress = el("div", "milestone-progress");
    var bar = svgEl("svg", { "class": "milestone-bar", viewBox: "0 0 100 10", preserveAspectRatio: "none", role: "img",
      "aria-label": done + "% of the way from " + fmt(floor) + " to " + fmt(next.target) + " lbs" }, progress);
    svgEl("rect", { "class": "split-track", width: 100, height: 10, rx: 5 }, bar);
    svgEl("rect", { "class": "split-fill", width: Math.max(2, done), height: 10, rx: 5 }, bar);
    var scale = el("p", "milestone-scale");
    scale.appendChild(el("span", null, fmt(floor)));
    scale.appendChild(el("b", null, done + "%"));
    scale.appendChild(el("span", null, fmt(next.target)));
    progress.appendChild(scale);

    var note = next.date ? "Based on past " + next.window + " days of activity: " + next.perWeek + " workouts a week" +
      (next.perWorkout ? ", " + fmt(next.perWorkout) + " lbs per workout on average" : "") + "."
      : next.window ? "There's no Tonal volume in the past " + next.window + " days to project from."
      : "Tonal's recent totals couldn't be read just now, so there's no projection.";
    els.next.replaceChildren(when, progress, el("p", "milestone-note", note));
  }

  // ---- Main chart ----

  function niceStep(span, count) {
    var raw = span / count, mag = Math.pow(10, Math.floor(Math.log10(raw))), n = raw / mag;
    return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * mag;
  }

  var geom = null;

  function drawChart() {
    var svg = els.chart;
    var W = Math.max(320, wrap.clientWidth), Ht = W < 600 ? 240 : 320;
    var m = { l: 52, r: W < 600 ? 56 : 70, t: 14, b: 28 };
    svg.setAttribute("viewBox", "0 0 " + W + " " + Ht);
    svg.setAttribute("width", W);
    svg.setAttribute("height", Ht);
    svg.replaceChildren();

    var shown = inRange();
    if (!shown.length) { geom = null; return; }
    var before = state.entries.filter(function (e) { return e.t < state.from; });
    var base = before.length ? before[before.length - 1].cum : 0;
    var lo = base, hi = shown[shown.length - 1].cum;

    // The dashed projection to the next milestone, when the range runs to today and the date isn't too far out.
    var next = state.next, x1 = Math.max(state.to, state.from + DAY), proj = null;
    if (next && next.date && rangeEndsNow() && next.date - state.to <= Math.max(state.to - state.from, 30 * DAY)) {
      proj = { t: next.date, v: next.target };
      x1 = Math.max(x1, next.date);
      hi = Math.max(hi, next.target);
    }
    if (hi - lo < 1000) hi = lo + 1000;
    var yStep = niceStep(hi - lo, 4);
    lo = Math.floor(lo / yStep) * yStep; hi = Math.ceil(hi / yStep) * yStep;
    var x0 = state.from;
    var X = function (t) { return m.l + (t - x0) / (x1 - x0) * (W - m.l - m.r); };
    var Y = function (v) { return Ht - m.b - (v - lo) / (hi - lo) * (Ht - m.t - m.b); };

    var grid = svgEl("g", { "class": "score-grid" }, svg);
    for (var v = lo; v <= hi + 1e-6; v += yStep) {
      svgEl("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v) }, grid);
      svgEl("text", { x: m.l - 8, y: Y(v) + 4, "text-anchor": "end" }, grid).textContent = short(v);
    }
    var spanDays = (x1 - x0) / DAY, ticks = W < 600 ? 3 : 6;
    for (var i = 0; i <= ticks; i++) {
      var t = x0 + (x1 - x0) * i / ticks;
      var label = spanDays > 400 ? new Date(t).toLocaleDateString("en-US", { month: "short", year: "numeric", timeZone: "UTC" })
        : fmtDate(t, spanDays > 300);
      svgEl("text", { x: X(t), y: Ht - 8, "text-anchor": i === 0 ? "start" : i === ticks ? "end" : "middle" }, grid).textContent = label;
    }

    // A dashed line at each milestone in view, labelled on the right.
    var marks = svgEl("g", { "class": "volume-marks" }, svg);
    for (var target = nextMilestone(lo - 1); target <= hi; target = nextMilestone(target)) {
      if (target <= lo) continue;
      svgEl("line", { x1: m.l, x2: W - m.r, y1: Y(target), y2: Y(target), "class": "volume-mark" }, marks);
      svgEl("text", { x: W - m.r + 8, y: Y(target) + 4, "class": "volume-mark-label" }, marks).textContent = short(target);
    }

    var pts = shown.map(function (e) { return [X(e.t), Y(e.cum)]; });
    var startPt = [X(state.from), Y(base)];
    var line = "M" + startPt[0].toFixed(1) + " " + startPt[1].toFixed(1) +
      pts.map(function (p) { return " L" + p[0].toFixed(1) + " " + p[1].toFixed(1); }).join("");
    var lastPt = pts[pts.length - 1];
    svgEl("path", { d: line + " L" + lastPt[0].toFixed(1) + " " + Y(lo) + " L" + startPt[0].toFixed(1) + " " + Y(lo) + " Z",
      "class": "volume-area" }, svg);
    svgEl("path", { d: line, "class": "score-line volume-line" }, svg);
    if (proj) {
      svgEl("path", { d: "M" + lastPt[0].toFixed(1) + " " + lastPt[1].toFixed(1) + " L" + X(proj.t).toFixed(1) + " " +
        Y(proj.v).toFixed(1), "class": "volume-projection" }, svg);
      svgEl("circle", { cx: X(proj.t), cy: Y(proj.v), r: 4, "class": "volume-projection-dot" }, svg);
    }
    // A dot where each milestone was reached.
    state.milestones.forEach(function (ms) {
      if (ms.entry.t < state.from || ms.entry.t > state.to) return;
      svgEl("circle", { cx: X(ms.entry.t), cy: Y(ms.entry.cum), r: 4.5, "class": "volume-milestone-dot" }, svg);
    });

    var cross = svgEl("g", { "class": "score-cross", visibility: "hidden" }, svg);
    svgEl("line", { y1: m.t, y2: Ht - m.b }, cross);
    var dot = svgEl("circle", { r: 4.5, "class": "score-dot volume-dot" }, cross);
    svgEl("rect", { x: m.l, y: m.t, width: W - m.l - m.r, height: Ht - m.t - m.b, "class": "chart-hit" }, svg);

    svg.setAttribute("aria-label", "Total weight lifted from " + fmtDate(state.from) + " to " + fmtDate(state.to) +
      ": " + fmt(shown[shown.length - 1].cum) + " lbs");
    geom = { m: m, X: X, Y: Y, shown: shown, cross: cross, dot: dot };
    state.hover = -1;
  }

  function showHover(index) {
    if (!geom || index < 0 || index >= geom.shown.length) { hideHover(); return; }
    state.hover = index;
    var e = geom.shown[index], x = geom.X(e.t);
    var line = geom.cross.querySelector("line");
    line.setAttribute("x1", x); line.setAttribute("x2", x);
    geom.dot.setAttribute("cx", x); geom.dot.setAttribute("cy", geom.Y(e.cum));
    geom.cross.setAttribute("visibility", "visible");

    var t = els.tooltip;
    t.replaceChildren();
    t.appendChild(el("div", "tip-date", fmtDate(e.t)));
    if (e.name) t.appendChild(el("div", "tip-title", e.name));
    [[fmt(e.cum), "lbs total"], ["+" + fmt(e.vol), "lbs this workout"]].forEach(function (r) {
      var row = el("div", "tip-row");
      row.appendChild(el("b", null, r[0]));
      row.appendChild(el("span", null, r[1]));
      t.appendChild(row);
    });
    var reached = state.milestones.filter(function (ms) { return ms.entry === e; })[0];
    if (reached) t.appendChild(el("div", "tip-milestone", "Reached " + short(reached.target)));
    if (e.id) t.appendChild(el("div", "tip-foot", "Click to open this workout"));
    t.hidden = false;
    var left = x + 14;
    if (left + t.offsetWidth > wrap.clientWidth) left = x - t.offsetWidth - 14;
    t.style.left = Math.max(0, left) + "px";
    t.style.top = Math.max(0, geom.m.t + 4) + "px";
  }

  function hideHover() {
    state.hover = -1;
    if (geom) geom.cross.setAttribute("visibility", "hidden");
    els.tooltip.hidden = true;
  }

  function nearest(px) {
    if (!geom || !geom.shown.length) return -1;
    var best = -1, bestD = Infinity;
    geom.shown.forEach(function (e, i) {
      var d = Math.abs(geom.X(e.t) - px);
      if (d < bestD) { bestD = d; best = i; }
    });
    return best;
  }

  function svgX(svg, event) {
    var r = svg.getBoundingClientRect();
    var vb = svg.viewBox.baseVal;
    return (event.clientX - r.left) * (vb && vb.width ? vb.width / r.width : 1);
  }

  function openWorkout(e) { if (e && e.id) window.location.href = "/workouts/" + encodeURIComponent(e.id); }

  els.chart.addEventListener("pointermove", function (event) { showHover(nearest(svgX(els.chart, event))); });
  els.chart.addEventListener("pointerleave", hideHover);
  els.chart.addEventListener("click", function (event) { openWorkout(geom && geom.shown[nearest(svgX(els.chart, event))]); });
  els.chart.addEventListener("keydown", function (event) {
    if (!geom || !geom.shown.length) return;
    var i = state.hover, n = geom.shown.length;
    if (event.key === "ArrowRight") i = i < 0 ? n - 1 : Math.min(n - 1, i + 1);
    else if (event.key === "ArrowLeft") i = i < 0 ? n - 1 : Math.max(0, i - 1);
    else if (event.key === "Home") i = 0;
    else if (event.key === "End") i = n - 1;
    else if (event.key === "Enter" && i >= 0) { openWorkout(geom.shown[i]); return; }
    else if (event.key === "Escape") { hideHover(); return; }
    else return;
    event.preventDefault();
    showHover(i);
  });
  els.chart.addEventListener("blur", hideHover);

  // ---- Range strip: the whole history, with a window you drag or resize ----

  var brush = null;

  function drawBrush() {
    var svg = els.brush, e = state.entries;
    var W = Math.max(320, wrap.clientWidth), Hb = 54, l = 52, r = W < 600 ? 56 : 70;
    svg.setAttribute("viewBox", "0 0 " + W + " " + Hb);
    svg.setAttribute("width", W);
    svg.setAttribute("height", Hb);
    svg.replaceChildren();
    var t0 = e[0].t, t1 = Math.max(e[e.length - 1].t, t0 + DAY), hi = e[e.length - 1].cum || 1;
    var X = function (t) { return l + (t - t0) / (t1 - t0) * (W - l - r); };
    var T = function (px) { return t0 + (px - l) / (W - l - r) * (t1 - t0); };
    var Y = function (v) { return Hb - 6 - v / hi * (Hb - 14); };
    svgEl("rect", { x: l, y: 2, width: W - l - r, height: Hb - 4, rx: 6, "class": "brush-track" }, svg);
    var d = "M" + X(t0) + " " + (Hb - 4) + e.map(function (x) { return " L" + X(x.t).toFixed(1) + " " + Y(x.cum).toFixed(1); }).join("") +
      " L" + X(t1) + " " + (Hb - 4) + " Z";
    svgEl("path", { d: d, "class": "brush-area" }, svg);
    var win = svgEl("rect", { y: 2, height: Hb - 4, rx: 6, "class": "brush-window" }, svg);
    var hl = svgEl("rect", { y: 10, width: 8, height: Hb - 20, rx: 3, "class": "brush-handle" }, svg);
    var hr = svgEl("rect", { y: 10, width: 8, height: Hb - 20, rx: 3, "class": "brush-handle" }, svg);
    brush = { X: X, T: T, t0: t0, t1: t1, win: win, hl: hl, hr: hr, l: l, r: W - r };
    placeBrush();
  }

  function placeBrush() {
    if (!brush) return;
    var a = brush.X(state.from), b = brush.X(state.to);
    brush.win.setAttribute("x", a); brush.win.setAttribute("width", Math.max(2, b - a));
    brush.hl.setAttribute("x", a - 4); brush.hr.setAttribute("x", b - 4);
  }

  var drag = null, frame = 0;
  function scheduleRedraw() {
    if (frame) return;
    frame = window.requestAnimationFrame(function () { frame = 0; placeBrush(); drawKpis(); drawChart(); });
  }

  els.brush.addEventListener("pointerdown", function (event) {
    if (!brush) return;
    var px = svgX(els.brush, event), a = brush.X(state.from), b = brush.X(state.to);
    if (Math.abs(px - a) <= 10) drag = { mode: "from" };
    else if (Math.abs(px - b) <= 10) drag = { mode: "to" };
    else if (px > a && px < b) drag = { mode: "move", offset: brush.T(px) - state.from, span: state.to - state.from };
    else drag = { mode: "new", anchor: brush.T(Math.min(brush.r, Math.max(brush.l, px))) };
    els.brush.setPointerCapture(event.pointerId);
    event.preventDefault();
  });
  els.brush.addEventListener("pointermove", function (event) {
    if (!brush) return;
    var px = svgX(els.brush, event), a = brush.X(state.from), b = brush.X(state.to);
    els.brush.classList.toggle("brush-resize", Math.abs(px - a) <= 10 || Math.abs(px - b) <= 10);
    if (!drag) return;
    var t = Math.min(brush.t1, Math.max(brush.t0, brush.T(px))), minSpan = 2 * DAY;
    if (drag.mode === "from") state.from = Math.min(t, state.to - minSpan);
    else if (drag.mode === "to") state.to = Math.max(t, state.from + minSpan);
    else if (drag.mode === "move") {
      var from = Math.min(brush.t1 - drag.span, Math.max(brush.t0, t - drag.offset));
      state.from = from; state.to = from + drag.span;
    } else {
      state.from = Math.min(drag.anchor, t); state.to = Math.max(drag.anchor, t);
      if (state.to - state.from < minSpan) state.to = Math.min(brush.t1, state.from + minSpan);
    }
    state.preset = null;
    hideHover();
    scheduleRedraw();
  });
  function endDrag() { if (drag) { drag = null; writeUrl(); } }
  els.brush.addEventListener("pointerup", endDrag);
  els.brush.addEventListener("pointercancel", endDrag);

  els.ranges.addEventListener("click", function (event) {
    var b = event.target.closest("[data-range]");
    if (!b) return;
    applyPreset(b.getAttribute("data-range"));
    writeUrl();
    hideHover();
    placeBrush(); drawKpis(); drawChart();
  });

  // ---- Milestone table ----

  function cell(tr, content, cls) {
    var td = el("td", cls);
    if (content instanceof Node) td.appendChild(content); else td.textContent = content;
    tr.appendChild(td);
    return td;
  }

  function link(e, text) {
    if (!e.id) return document.createTextNode(text);
    var a = el("a", null, text);
    a.href = "/workouts/" + encodeURIComponent(e.id);
    return a;
  }

  function drawTable() {
    els.table.replaceChildren();
    var next = state.next;
    if (next) {
      var tr = el("tr", "milestone-next");
      var name = el("span", null, fmt(next.target));
      name.appendChild(el("em", "tag-inline", "in progress"));
      cell(tr, name);
      cell(tr, next.date ? "Projected " + fmtDate(next.date) : fmt(next.remaining) + " lbs to go");
      // So far, plus the projection marked with ~ when there is one.
      cell(tr, next.daysAway != null ? fmt(next.soFar) + " + ~" + fmt(next.daysAway) + " = ~" + fmt(next.soFar + next.daysAway)
        : fmt(next.soFar), "col-num");
      cell(tr, next.moreWorkouts ? fmt(next.workouts) + " + ~" + fmt(next.moreWorkouts) + " = ~" +
        fmt(next.workouts + next.moreWorkouts) : fmt(next.workouts), "col-num");
      cell(tr, next.workouts ? fmt(next.lifted / next.workouts) : "\u2014", "col-num");
      els.table.appendChild(tr);
    }
    state.milestones.slice().reverse().forEach(function (ms) {
      var row = el("tr");
      cell(row, fmt(ms.target));
      cell(row, link(ms.entry, fmtDate(ms.entry.t)));
      cell(row, fmt(ms.days), "col-num");
      cell(row, fmt(ms.workouts), "col-num");
      cell(row, ms.workouts ? fmt(ms.lifted / ms.workouts) : "\u2014", "col-num");
      els.table.appendChild(row);
    });
    els.intro.textContent = (state.step === SMALL_STEP ? "Every 500,000 lbs, until you pass 3 million; then every million. "
      : "Every million lbs. ") + "Days and workouts count from the milestone " +
      "before (the first from your first workout)" + (next && next.window ? "; the projection uses your pace over the past " +
      next.window + " days, as on the dashboard." : ".");
  }


  // ---- Start ----

  function render(history, totalData) {
    var total = totalData && typeof totalData.total === "number" ? totalData.total : null;
    var built = build(history.workouts || [], total);
    state.entries = built.entries;
    if (!state.entries.length) {
      els.summary.textContent = "There's no lifted volume in your Tonal history yet.";
      els.body.hidden = true;
      return;
    }
    state.total = total;
    state.step = stepFor(total != null ? total : state.entries[state.entries.length - 1].cum);
    state.milestones = milestonesOf(state.entries);
    state.next = inProgress(state.entries, state.milestones, totalData && totalData.prediction);
    var e = state.entries;
    els.summary.textContent = plural(e.length, "workout", "workouts") + " with weight lifted, from " + fmtDate(e[0].t) + " to " +
      fmtDate(e[e.length - 1].t) + ", read from Tonal and never kept on our server.";
    els.note.textContent = total == null
      ? "Tonal's lifetime total couldn't be read just now, so this is the sum of your workouts and there's no projection."
      : built.scale === 1 ? "The total is Tonal's own lifetime figure."
      : "The total is Tonal's own lifetime figure. Your workouts add up to " + fmt(built.sum) + " lbs, " +
        Math.abs((1 / built.scale - 1) * 100).toFixed(2) + "% " + (built.scale < 1 ? "more" : "less") +
        ", so the line is scaled by that much to end on Tonal's total and match the dashboard.";
    if (!state.from || state.preset) applyPreset(state.preset || "all");
    els.body.hidden = false;
    drawBrush(); drawKpis(); drawNext(); drawChart(); drawTable();
  }

  function start(force) {
    els.loading.hidden = false;
    els.error.hidden = true;
    els.reload.disabled = true;
    var user = app.getAttribute("data-user");
    Promise.all([H.load(user, force, app.getAttribute("data-version")), loadTotal(user, force)]).then(function (results) {
      render(results[0], results[1]);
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

  var resizeTimer = 0;
  window.addEventListener("resize", function () {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(function () {
      if (!state.entries.length) return;
      hideHover(); drawBrush(); drawChart();
    }, 120);
  });
})();

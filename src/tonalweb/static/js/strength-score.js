// Strength Score: Tonal's score over time with a range you pick, the change over that range and since the
// last workout, today's muscle-group scores, and where you sit among Tonal members. Also fills the
// dashboard's score tile. The data is one quick request, kept for 15 minutes in this tab only.
(function () {
  "use strict";

  var page = document.getElementById("score-app");
  var tile = document.getElementById("score-tile");
  if (!page && !tile) return;

  var CountUp = window.TonalWebCountUp;
  var SVG = "http://www.w3.org/2000/svg";
  var DAY = 86400000;
  var CACHE_MS = 15 * 60 * 1000;
  // Overall is the light, heavier line; the regions use three hues checked for colour-blind separation on this surface.
  var SERIES = [
    { key: "overall", label: "Overall", color: "#eef1f4", width: 2.75 },
    { key: "upper", label: "Upper", color: "#338ced", width: 2 },
    { key: "core", label: "Core", color: "#e76624", width: 2 },
    { key: "lower", label: "Lower", color: "#00a888", width: 2 }
  ];
  var GROUP_LABELS = { all: "All members", Male: "Men", Female: "Women" };

  // ---- Data ----

  function fmt(n) { return Math.round(n).toLocaleString("en-US"); }
  function signed(n) { return (n > 0 ? "+" : n < 0 ? "\u2212" : "\u00b1") + fmt(Math.abs(n)); }
  function pct(n, base) {
    if (!base) return "";
    var p = (n / base) * 100;
    var digits = Math.abs(p) < 10 ? 1 : 0;
    return (p > 0 ? "+" : p < 0 ? "\u2212" : "\u00b1") + Math.abs(p).toFixed(digits) + "%";
  }
  function tone(n) { return n > 0 ? "up" : n < 0 ? "down" : "flat"; }
  function fmtDate(t, withYear) {
    var d = new Date(t);
    var opts = { month: "short", day: "numeric", timeZone: "UTC" };
    if (withYear !== false) opts.year = "numeric";
    return d.toLocaleDateString("en-US", opts);
  }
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

  function load(user) {
    var key = "tw-history:score:" + user;
    try {
      var cached = JSON.parse(window.sessionStorage.getItem(key) || "null");
      if (cached && Date.now() - cached.at < CACHE_MS) return Promise.resolve(cached.data);
    } catch (e) { /* ignore a bad cache */ }
    return fetch("/api/strength-score", { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (response) {
        if (response.status === 401) { window.location.href = "/login"; throw new Error("Your session ended."); }
        if (!response.ok) throw new Error("We couldn't reach Tonal for your Strength Score just now. Try again in a minute.");
        return response.json();
      })
      .then(function (data) {
        try { window.sessionStorage.setItem(key, JSON.stringify({ at: Date.now(), data: data })); } catch (e) { /* full */ }
        return data;
      });
  }

  // Rows become entries with a UTC-midnight-based time so dates never shift with the viewer's zone.
  function entriesOf(data) {
    var c = {};
    (data.columns || []).forEach(function (name, i) { c[name] = i; });
    return (data.history || []).map(function (row) {
      var hm = (row[c.time] || "12:00").split(":");
      var v = {};
      SERIES.forEach(function (s) { v[s.key] = row[c[s.key]]; });
      return { t: Date.parse(row[c.date] + "T00:00:00Z") + (+hm[0] * 60 + +hm[1]) * 60000, v: v, id: row[c.activityId] };
    }).filter(function (e) { return !isNaN(e.t) && e.v.overall != null; });
  }

  function lastChange(entries) {
    if (entries.length < 2) return null;
    var a = entries[entries.length - 2], b = entries[entries.length - 1], out = { from: a, to: b, d: {} };
    SERIES.forEach(function (s) {
      out.d[s.key] = a.v[s.key] != null && b.v[s.key] != null ? b.v[s.key] - a.v[s.key] : null;
    });
    return out;
  }

  function bestBenchmark(data) {
    var b = data.benchmarks || {};
    return b.all || b[data.gender] || null;
  }

  // ---- Counting up to today's scores ----

  // nodes: {series key: {node, value}}. Each score starts from where it was before the last workout.
  function countItems(nodes, change) {
    return Object.keys(nodes).filter(function (key) { return change && change.d[key]; }).map(function (key) {
      return { node: nodes[key].node, from: nodes[key].value - change.d[key], to: nodes[key].value, keepColor: true };
    });
  }

  // Scores keep their color whether or not the count plays.
  function colorScores(nodes, change) {
    countItems(nodes, change).forEach(function (x) { CountUp.color(x.node, x.to - x.from); });
  }

  function countScores(user, place, mark, items, target) {
    if (!items.length || CountUp.alreadyShown(user, place, mark)) return;
    CountUp.whenSeen(target, function () {
      CountUp.remember(user, place, mark);
      CountUp.run(items);
    });
  }

  // The dashboard's lifted total counts along with the scores. When the score tile is off screen (phones), or there
  // are no scores to count, the total goes ahead on its own and the scores wait until you scroll to them.
  function countDashboard(user, change, nodes) {
    var items = countItems(nodes || {}, change), mark = change ? change.to.id || change.to.t : "";
    var total = document.getElementById("kpi-volume"), volume = [];
    if (total) {
      var now = Number(total.getAttribute("data-value")), last = Number(total.getAttribute("data-last"));
      if (now > 0 && last > 0 && last < now) volume.push({ node: total, from: now - last, to: now });
    }
    if (CountUp.alreadyShown(user, "dashboard-scores", mark)) items = [];
    if (volume.length && CountUp.alreadyShown(user, "dashboard-volume", volume[0].to)) volume = [];
    CountUp.whenSeen(null, function () {
      var together = items.length > 0 && CountUp.onScreen(tile);
      if (volume.length) CountUp.remember(user, "dashboard-volume", volume[0].to);
      if (together) CountUp.remember(user, "dashboard-scores", mark);
      CountUp.run(together ? volume.concat(items) : volume);
      if (!together) countScores(user, "dashboard-scores", mark, items, tile);
    });
  }

  // ---- Dashboard tile ----

  function fillTile(data) {
    var entries = entriesOf(data);
    var cur = data.current || {};
    var overall = cur.overall != null ? cur.overall : entries.length ? entries[entries.length - 1].v.overall : null;
    var change = lastChange(entries), user = tile.getAttribute("data-user");
    if (overall == null) { countDashboard(user, null); return; }
    var nodes = { overall: { node: document.getElementById("tile-overall"), value: overall } };
    nodes.overall.node.textContent = fmt(overall);
    var regions = document.getElementById("tile-regions");
    (cur.regions || []).forEach(function (r) {
      var cell = el("div", "tile-region");
      var score = cell.appendChild(el("b", null, fmt(r.score)));
      if (r.score != null) nodes[r.key] = { node: score, value: r.score };
      cell.appendChild(el("span", null, r.name));
      regions.appendChild(cell);
    });
    var delta = document.getElementById("tile-delta");
    if (change) {
      delta.textContent = signed(change.d.overall) + " last workout";
      delta.classList.add("score-delta-" + tone(change.d.overall));
    }
    var bench = bestBenchmark(data);
    if (bench && bench.percentile != null) document.getElementById("tile-rank").textContent = "Higher than " + bench.percentile + "% of Tonal members";
    tile.hidden = false;
    colorScores(nodes, change);
    countDashboard(user, change, nodes);
  }

  if (tile) {
    load(tile.getAttribute("data-user")).then(fillTile, function () {
      countDashboard(tile.getAttribute("data-user"), null); // no scores: the lifted total still counts
    });
  }
  if (!page) return;

  // ---- Strength page ----

  var els = {
    summary: document.getElementById("score-summary"),
    rank: document.getElementById("score-rank"),
    error: document.getElementById("score-error"),
    body: document.getElementById("score-body"),
    ranges: document.getElementById("score-ranges"),
    span: document.getElementById("score-span"),
    tiles: document.getElementById("score-tiles"),
    chart: document.getElementById("score-chart"),
    brush: document.getElementById("score-brush"),
    tooltip: document.getElementById("score-tooltip"),
    families: document.getElementById("score-families"),
    familyGrid: document.getElementById("family-grid"),
    bench: document.getElementById("score-benchmark"),
    benchGroups: document.getElementById("bench-groups"),
    benchFact: document.getElementById("bench-fact"),
    benchChart: document.getElementById("bench-chart"),
    benchNote: document.getElementById("bench-note")
  };
  var wrap = els.chart.parentNode;
  wrap.appendChild(els.tooltip);

  var state = { entries: [], data: null, shown: {}, preset: "365", from: 0, to: 0, hover: -1, benchGroup: "all" };
  SERIES.forEach(function (s) { state.shown[s.key] = true; });

  function readUrl() {
    var params = new URLSearchParams(window.location.search);
    var r = params.get("range");
    if (r && /^(30|90|365|all)$/.test(r)) state.preset = r;
    var lines = params.get("lines");
    if (lines) SERIES.forEach(function (s) { state.shown[s.key] = lines.split(",").indexOf(s.key) >= 0; });
  }
  function writeUrl() {
    var params = new URLSearchParams(window.location.search);
    if (state.preset && state.preset !== "365") params.set("range", state.preset); else params.delete("range");
    var on = SERIES.filter(function (s) { return state.shown[s.key]; }).map(function (s) { return s.key; });
    if (on.length < SERIES.length) params.set("lines", on.join(",")); else params.delete("lines");
    var q = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (q ? "?" + q : "") + window.location.hash);
  }

  function applyPreset(preset) {
    var e = state.entries, last = e[e.length - 1].t;
    state.preset = preset;
    state.to = last;
    state.from = preset === "all" ? e[0].t : Math.max(e[0].t, last - Number(preset) * DAY);
  }

  function inRange() {
    return state.entries.filter(function (e) { return e.t >= state.from && e.t <= state.to; });
  }

  // ---- Tiles: one per line, showing the change over the range and since the last workout ----

  function drawTiles() {
    var shown = inRange();
    var change = lastChange(state.entries);
    var nodes = {};
    els.tiles.replaceChildren();
    SERIES.forEach(function (s) {
      var btn = el("button", "score-tile-btn");
      btn.type = "button";
      btn.setAttribute("aria-pressed", state.shown[s.key] ? "true" : "false");
      btn.title = (state.shown[s.key] ? "Hide " : "Show ") + s.label + " on the chart";
      var head = el("span", "st-head");
      var swatch = el("i", "st-swatch");
      swatch.style.background = s.color;
      head.appendChild(swatch);
      head.appendChild(el("span", null, s.label));
      btn.appendChild(head);

      var values = shown.filter(function (e) { return e.v[s.key] != null; });
      var end = values.length ? values[values.length - 1].v[s.key] : null;
      var value = btn.appendChild(el("b", "st-value", end != null ? fmt(end) : "\u2014"));
      if (end != null) nodes[s.key] = { node: value, value: end };

      var range = el("span", "st-line");
      if (values.length > 1) {
        var start = values[0].v[s.key], d = end - start;
        var strong = el("strong", "score-delta-" + tone(d), signed(d) + " (" + pct(d, start) + ")");
        range.appendChild(strong);
        range.appendChild(document.createTextNode(" this range"));
      } else {
        range.textContent = values.length ? "One score in this range" : "No scores in this range";
      }
      btn.appendChild(range);

      var lw = el("span", "st-line");
      if (change && change.d[s.key] != null) {
        lw.appendChild(el("strong", "score-delta-" + tone(change.d[s.key]), signed(change.d[s.key])));
        lw.appendChild(document.createTextNode(" last workout"));
      }
      btn.appendChild(lw);

      btn.addEventListener("click", function () {
        var on = SERIES.filter(function (x) { return state.shown[x.key]; }).length;
        if (state.shown[s.key] && on === 1) return; // keep at least one line
        state.shown[s.key] = !state.shown[s.key];
        writeUrl();
        drawTiles();
        drawChart();
      });
      els.tiles.appendChild(btn);
    });

    var days = Math.round((state.to - state.from) / DAY);
    els.span.textContent = fmtDate(state.from) + " \u2013 " + fmtDate(state.to) + " \u00b7 " + shown.length +
      (shown.length === 1 ? " score" : " scores") + " over " + fmt(days) + (days === 1 ? " day" : " days");
    Array.prototype.forEach.call(els.ranges.querySelectorAll("[data-range]"), function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-range") === state.preset ? "true" : "false");
    });
    // The change is the last workout's, so it only colors the tiles while they show the latest scores.
    if (shown.length && shown[shown.length - 1] === state.entries[state.entries.length - 1]) colorScores(nodes, change);
    return nodes;
  }

  // ---- Main chart ----

  function niceStep(span, count) {
    var raw = span / count, mag = Math.pow(10, Math.floor(Math.log10(raw))), n = raw / mag;
    return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * mag;
  }

  var geom = null;

  function drawChart() {
    var svg = els.chart;
    var W = Math.max(320, wrap.clientWidth), H = W < 600 ? 240 : 320;
    var m = { l: 46, r: W < 600 ? 92 : 112, t: 14, b: 28 };
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);
    svg.setAttribute("width", W);
    svg.setAttribute("height", H);
    svg.replaceChildren();

    var shown = inRange();
    var lines = SERIES.filter(function (s) { return state.shown[s.key]; });
    var lo = Infinity, hi = -Infinity;
    shown.forEach(function (e) {
      lines.forEach(function (s) { var v = e.v[s.key]; if (v != null) { lo = Math.min(lo, v); hi = Math.max(hi, v); } });
    });
    if (!isFinite(lo)) { geom = null; return; }
    if (hi - lo < 20) { lo -= 10; hi += 10; }
    var step = niceStep(hi - lo, 4);
    lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step;
    var x0 = state.from, x1 = Math.max(state.to, state.from + DAY);
    var X = function (t) { return m.l + (t - x0) / (x1 - x0) * (W - m.l - m.r); };
    var Y = function (v) { return H - m.b - (v - lo) / (hi - lo) * (H - m.t - m.b); };

    var grid = svgEl("g", { "class": "score-grid" }, svg);
    for (var v = lo; v <= hi + 1e-9; v += step) {
      svgEl("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v) }, grid);
      svgEl("text", { x: m.l - 8, y: Y(v) + 4, "text-anchor": "end" }, grid).textContent = fmt(v);
    }
    var spanDays = (x1 - x0) / DAY, ticks = W < 600 ? 3 : 6;
    for (var i = 0; i <= ticks; i++) {
      var t = x0 + (x1 - x0) * i / ticks;
      var label = spanDays > 400 ? new Date(t).toLocaleDateString("en-US", { month: "short", year: "numeric", timeZone: "UTC" })
        : fmtDate(t, spanDays > 300);
      svgEl("text", { x: X(t), y: H - 8, "text-anchor": i === 0 ? "start" : i === ticks ? "end" : "middle" }, grid).textContent = label;
    }

    // Overall last, so it sits on top of the region lines.
    var order = lines.filter(function (s) { return s.key !== "overall"; })
      .concat(lines.filter(function (s) { return s.key === "overall"; }));
    var ends = [];
    order.forEach(function (s) {
      var pts = shown.filter(function (e) { return e.v[s.key] != null; });
      if (!pts.length) return;
      var d = pts.map(function (e, k) { return (k ? "L" : "M") + X(e.t).toFixed(1) + " " + Y(e.v[s.key]).toFixed(1); }).join(" ");
      svgEl("path", { d: d, "class": "score-line", stroke: s.color, "stroke-width": s.width }, svg);
      if (pts.length === 1) svgEl("circle", { cx: X(pts[0].t), cy: Y(pts[0].v[s.key]), r: 4, fill: s.color }, svg);
      var last = pts[pts.length - 1];
      ends.push({ s: s, y: Y(last.v[s.key]), x: X(last.t), v: last.v[s.key] });
    });

    // Direct labels at the right end, nudged apart so they never overlap.
    ends.sort(function (a, b) { return a.y - b.y; });
    for (var k = 1; k < ends.length; k++) if (ends[k].y - ends[k - 1].y < 15) ends[k].y = ends[k - 1].y + 15;
    var overflow = ends.length ? ends[ends.length - 1].y - (H - m.b) : 0;
    if (overflow > 0) ends.forEach(function (e) { e.y -= overflow; });
    ends.forEach(function (e) {
      var g = svgEl("g", { "class": "score-end" }, svg);
      svgEl("text", { x: W - m.r + 8, y: e.y + 4, fill: e.s.color }, g).textContent = e.s.label;
      svgEl("text", { x: W - m.r + 8, y: e.y + 4, dx: W < 600 ? 50 : 58, "class": "score-end-value" }, g).textContent = fmt(e.v);
    });

    var cross = svgEl("g", { "class": "score-cross", visibility: "hidden" }, svg);
    svgEl("line", { y1: m.t, y2: H - m.b }, cross);
    var dots = {};
    lines.forEach(function (s) { dots[s.key] = svgEl("circle", { r: 4.5, fill: s.color, "class": "score-dot" }, cross); });
    var hit = svgEl("rect", { x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b, "class": "chart-hit" }, svg);

    geom = { W: W, H: H, m: m, X: X, Y: Y, shown: shown, cross: cross, dots: dots, lines: lines, hit: hit };
    state.hover = -1;
  }

  function showHover(index) {
    if (!geom || index < 0 || index >= geom.shown.length) { hideHover(); return; }
    state.hover = index;
    var e = geom.shown[index], x = geom.X(e.t);
    var line = geom.cross.querySelector("line");
    line.setAttribute("x1", x); line.setAttribute("x2", x);
    geom.lines.forEach(function (s) {
      var dot = geom.dots[s.key];
      if (e.v[s.key] == null) { dot.setAttribute("visibility", "hidden"); return; }
      dot.setAttribute("visibility", "visible");
      dot.setAttribute("cx", x); dot.setAttribute("cy", geom.Y(e.v[s.key]));
    });
    geom.cross.setAttribute("visibility", "visible");

    var all = state.entries, at = all.indexOf(e), prev = at > 0 ? all[at - 1] : null;
    var t = els.tooltip;
    t.replaceChildren();
    t.appendChild(el("div", "tip-date", fmtDate(e.t) + (prev ? " \u00b7 vs " + fmtDate(prev.t, false) : " \u00b7 first score")));
    geom.lines.forEach(function (s) {
      if (e.v[s.key] == null) return;
      var row = el("div", "tip-row score-tip-row");
      var sw = el("i", "st-swatch");
      sw.style.background = s.color;
      row.appendChild(sw);
      row.appendChild(el("span", "tip-name", s.label));
      row.appendChild(el("b", null, fmt(e.v[s.key])));
      if (prev && prev.v[s.key] != null) {
        var d = e.v[s.key] - prev.v[s.key];
        row.appendChild(el("span", "score-delta-" + tone(d), signed(d)));
      }
      t.appendChild(row);
    });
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

  els.chart.addEventListener("pointermove", function (event) { showHover(nearest(svgX(els.chart, event))); });
  els.chart.addEventListener("pointerleave", hideHover);
  els.chart.addEventListener("click", function (event) {
    var i = nearest(svgX(els.chart, event));
    var e = geom && geom.shown[i];
    if (e && e.id) window.location.href = "/workouts/" + encodeURIComponent(e.id);
  });
  els.chart.addEventListener("keydown", function (event) {
    if (!geom || !geom.shown.length) return;
    var i = state.hover;
    if (event.key === "ArrowRight") i = i < 0 ? geom.shown.length - 1 : Math.min(geom.shown.length - 1, i + 1);
    else if (event.key === "ArrowLeft") i = i < 0 ? geom.shown.length - 1 : Math.max(0, i - 1);
    else if (event.key === "Home") i = 0;
    else if (event.key === "End") i = geom.shown.length - 1;
    else if (event.key === "Enter" && i >= 0 && geom.shown[i].id) {
      window.location.href = "/workouts/" + encodeURIComponent(geom.shown[i].id); return;
    } else if (event.key === "Escape") { hideHover(); return; }
    else return;
    event.preventDefault();
    showHover(i);
  });
  els.chart.addEventListener("blur", hideHover);

  // ---- Range strip: the whole history, with a window you drag or resize ----

  var brush = null;

  function drawBrush() {
    var svg = els.brush, e = state.entries;
    var W = Math.max(320, wrap.clientWidth), H = 54, l = 46, r = W < 600 ? 92 : 112;
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);
    svg.setAttribute("width", W);
    svg.setAttribute("height", H);
    svg.replaceChildren();
    var t0 = e[0].t, t1 = Math.max(e[e.length - 1].t, t0 + DAY);
    var lo = Infinity, hi = -Infinity;
    e.forEach(function (x) { lo = Math.min(lo, x.v.overall); hi = Math.max(hi, x.v.overall); });
    if (hi === lo) hi = lo + 1;
    var X = function (t) { return l + (t - t0) / (t1 - t0) * (W - l - r); };
    var T = function (px) { return t0 + (px - l) / (W - l - r) * (t1 - t0); };
    var Y = function (v) { return H - 6 - (v - lo) / (hi - lo) * (H - 14); };
    svgEl("rect", { x: l, y: 2, width: W - l - r, height: H - 4, rx: 6, "class": "brush-track" }, svg);
    var d = "M" + X(t0) + " " + (H - 4) + e.map(function (x) { return " L" + X(x.t).toFixed(1) + " " + Y(x.v.overall).toFixed(1); }).join("") +
      " L" + X(t1) + " " + (H - 4) + " Z";
    svgEl("path", { d: d, "class": "brush-area" }, svg);
    var win = svgEl("rect", { y: 2, height: H - 4, rx: 6, "class": "brush-window" }, svg);
    var hl = svgEl("rect", { y: 10, width: 8, height: H - 20, rx: 3, "class": "brush-handle" }, svg);
    var hr = svgEl("rect", { y: 10, width: 8, height: H - 20, rx: 3, "class": "brush-handle" }, svg);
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
    frame = window.requestAnimationFrame(function () { frame = 0; placeBrush(); drawTiles(); drawChart(); });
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
    placeBrush(); drawTiles(); drawChart();
  });

  // ---- Muscle groups today ----

  function drawFamilies(current) {
    if (!current || !current.regions || !current.regions.length) return;
    var max = 0;
    current.regions.forEach(function (r) { r.families.forEach(function (f) { max = Math.max(max, f.score); }); });
    var scale = Math.ceil((max * 1.05) / 250) * 250 || 1;
    current.regions.forEach(function (r) {
      var s = SERIES.filter(function (x) { return x.key === r.key; })[0];
      var col = el("div", "family-col");
      var head = el("div", "family-head");
      var sw = el("i", "st-swatch");
      if (s) sw.style.background = s.color;
      head.appendChild(sw);
      head.appendChild(el("span", null, r.name));
      head.appendChild(el("b", null, fmt(r.score)));
      col.appendChild(head);
      // Flag the lowest muscle group in each region: the one with the most room to bring up.
      var low = r.families.length > 1 ? r.families[r.families.length - 1].name : null;
      r.families.forEach(function (f) {
        var a = el("a", "family-row" + (f.name === low ? " family-weak" : ""));
        a.href = "/movements?" + new URLSearchParams([["muscle", f.name], ["scope", "all"]]).toString();
        a.title = "Movements that train " + f.name;
        var name = el("span", "family-name", f.name);
        if (f.name === low) name.appendChild(el("em", "family-flag", "lowest"));
        a.appendChild(name);
        a.appendChild(el("b", null, fmt(f.score)));
        var bar = el("span", "family-bar");
        var fill = el("span", "family-fill");
        fill.style.width = Math.max(2, f.score / scale * 100).toFixed(1) + "%";
        if (s) fill.style.background = s.color;
        bar.appendChild(fill);
        a.appendChild(bar);
        col.appendChild(a);
      });
      els.familyGrid.appendChild(col);
    });
    els.families.hidden = false;
  }

  // ---- Benchmark ----

  function drawBenchmark() {
    var data = state.data, benches = data.benchmarks || {};
    var groups = ["all", "Male", "Female"].filter(function (g) { return benches[g] && benches[g].points && benches[g].points.length; });
    if (!groups.length) {
      var any = bestBenchmark(data);
      if (!any || any.percentile == null) return;
    }
    if (groups.indexOf(state.benchGroup) < 0) state.benchGroup = groups[0];
    els.benchGroups.replaceChildren();
    groups.forEach(function (g) {
      var b = el("button", "heat-year", GROUP_LABELS[g]);
      b.type = "button";
      b.setAttribute("aria-pressed", g === state.benchGroup ? "true" : "false");
      b.addEventListener("click", function () { state.benchGroup = g; drawBenchmark(); });
      els.benchGroups.appendChild(b);
    });

    var bench = benches[state.benchGroup];
    var score = (data.current && data.current.overall) || (bench && bench.score);
    els.benchFact.replaceChildren();
    if (bench && bench.percentile != null) {
      els.benchFact.appendChild(document.createTextNode("Your score of "));
      els.benchFact.appendChild(el("b", null, fmt(score)));
      els.benchFact.appendChild(document.createTextNode(" is higher than "));
      els.benchFact.appendChild(el("b", "bench-pct", bench.percentile + "%"));
      els.benchFact.appendChild(document.createTextNode(" of " + (state.benchGroup === "all" ? "all Tonal members" :
        state.benchGroup === "Male" ? "men on Tonal" : "women on Tonal") + "."));
    }

    var svg = els.benchChart;
    svg.replaceChildren();
    els.bench.hidden = false; // measure the card while it is visible
    if (!bench || !bench.points.length) { els.bench.hidden = false; return; }
    var W = Math.max(280, svg.parentNode.clientWidth - 2), H = 150, l = 8, r = 8, t = 22, b = 22;
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);
    svg.setAttribute("width", W);
    svg.setAttribute("height", H);
    var pts = bench.points, xmax = Math.max(pts[pts.length - 1][0], score || 0) * 1.08, ymax = 0;
    pts.forEach(function (p) { ymax = Math.max(ymax, p[1]); });
    var X = function (v) { return l + v / xmax * (W - l - r); };
    var Y = function (v) { return H - b - v / (ymax || 1) * (H - t - b); };
    var line = pts.map(function (p, i) { return (i ? "L" : "M") + X(p[0]).toFixed(1) + " " + Y(p[1]).toFixed(1); }).join(" ");
    svgEl("path", { d: line + " L" + X(pts[pts.length - 1][0]) + " " + Y(0) + " L" + X(pts[0][0]) + " " + Y(0) + " Z", "class": "bench-area" }, svg);
    svgEl("path", { d: line, "class": "bench-line" }, svg);
    svgEl("line", { x1: l, x2: W - r, y1: Y(0), y2: Y(0), "class": "bench-axis" }, svg);
    var step = niceStep(xmax, 4);
    for (var v = 0; v <= xmax; v += step) {
      var tick = svgEl("text", { x: X(v), y: H - 6, "text-anchor": v === 0 ? "start" : "middle", "class": "bench-tick" }, svg);
      tick.textContent = fmt(v);
      // Near the right edge, slide the number left so it isn't cut off.
      if (v) tick.setAttribute("x", Math.min(X(v), W - 1 - tick.getComputedTextLength() / 2));
    }
    if (score) {
      var sx = X(score);
      svgEl("line", { x1: sx, x2: sx, y1: t - 4, y2: Y(0), "class": "bench-you" }, svg);
      svgEl("circle", { cx: sx, cy: t - 8, r: 4, "class": "bench-you-dot" }, svg);
      svgEl("text", { x: sx - 8, y: t - 4, "text-anchor": "end", "class": "bench-you-label" }, svg).textContent = "You \u00b7 " + fmt(score);
    }
    svg.setAttribute("aria-label", "How Tonal members' scores are spread, with yours at " + fmt(score));
    els.benchNote.textContent = "Share of " + (state.benchGroup === "all" ? "members" : GROUP_LABELS[state.benchGroup].toLowerCase()) +
      " at each score, in 50-point steps, from Tonal.";
    els.bench.hidden = false;
  }

  // ---- Start ----

  function render(data) {
    state.data = data;
    state.entries = entriesOf(data);
    if (!state.entries.length) {
      els.summary.textContent = "Tonal has no Strength Score for you yet. It appears after your first strength workout.";
      return;
    }
    var first = state.entries[0], last = state.entries[state.entries.length - 1];
    els.summary.textContent = fmt(state.entries.length) + " scores from " + fmtDate(first.t) + " to " + fmtDate(last.t) +
      ", read live from Tonal and never kept on our server.";
    var bench = bestBenchmark(data);
    if (bench && bench.percentile != null) {
      els.rank.replaceChildren(el("b", null, bench.percentile + "%"), document.createTextNode(" of Tonal members score lower"));
      els.rank.hidden = false;
    }
    applyPreset(state.preset || "365");
    els.body.hidden = false;
    drawBrush();
    var nodes = drawTiles(), change = lastChange(state.entries);
    drawChart();
    drawFamilies(data.current);
    drawBenchmark();
    if (change) countScores(page.getAttribute("data-user"), "strength-scores", change.to.id || change.to.t,
      countItems(nodes, change), els.tiles);
  }

  readUrl();
  load(page.getAttribute("data-user")).then(render).catch(function (error) {
    els.summary.textContent = "";
    els.error.textContent = error.message;
    els.error.hidden = false;
  });

  var resizeTimer = 0;
  window.addEventListener("resize", function () {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(function () {
      if (!state.entries.length) return;
      hideHover(); drawBrush(); drawChart();
      if (!els.bench.hidden) drawBenchmark();
    }, 120);
  });
})();

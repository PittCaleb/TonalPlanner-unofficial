// Calendar heatmap: one square per day, shaded by workouts, volume or PRs set, for the past
// 12 months or any calendar year, with totals and averages for each day of the week beside it.
// Shades are fixed across years so years compare fairly. The calendar page has the year buttons
// and totals; the dashboard shows a compact copy of the past 12 months.
(function () {
  "use strict";

  var H = window.TonalWebHistory;
  var app = document.querySelector("[data-heatmap]");
  if (!app || !H) return;

  var SVG = "http://www.w3.org/2000/svg";
  var DAY = 86400000;
  var els = {
    summary: document.getElementById("history-summary"),
    loading: document.getElementById("history-loading"),
    error: document.getElementById("history-error"),
    body: document.getElementById("calendar-body"),
    card: document.getElementById("heat-card"),
    years: document.getElementById("heat-years"),
    headline: document.getElementById("heat-headline"),
    map: document.getElementById("heatmap"),
    legend: document.getElementById("heat-legend"),
    kpis: document.getElementById("heat-kpis"),
    tooltip: document.getElementById("chart-tooltip"),
    reload: document.getElementById("reload-history")
  };
  var metricButtons = Array.prototype.slice.call(document.querySelectorAll(".heat-metric"));

  var METRICS = {
    workouts: { label: "Workouts", value: function (d) { return d.workouts.length; } },
    volume: { label: "Volume", value: function (d) { return d.volume; } },
    prs: { label: "PRs set", value: function (d) { return d.prs; } }
  };

  var compact = app.getAttribute("data-heatmap") === "compact";
  var state = { range: "past", metric: "workouts" };
  var WEEKDAYS = [0, 1, 2, 3, 4, 5, 6].map(function (i) {
    var d = new Date(2023, 0, 1 + i); // a Sunday, so i is the day of the week
    return { short: d.toLocaleDateString(undefined, { weekday: "short" }), long: d.toLocaleDateString(undefined, { weekday: "long" }) };
  });
  var days = {};        // YYYY-MM-DD -> {workouts: [...], volume, prs}
  var thresholds = {};  // metric -> [t1, t2, t3]: a value above tN is at least level N + 1
  var firstYear = new Date().getFullYear();
  var cells = [];       // the days drawn, in order, for hover and keys
  var current = -1;

  // ---- Dates, kept as local calendar days ----

  function parse(iso) {
    var p = iso.split("-");
    return new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2]));
  }
  function iso(date) {
    return date.getFullYear() + "-" + String(date.getMonth() + 1).padStart(2, "0") + "-" + String(date.getDate()).padStart(2, "0");
  }
  function addDays(date, n) { return new Date(date.getFullYear(), date.getMonth(), date.getDate() + n); }
  function today() { var now = new Date(); return new Date(now.getFullYear(), now.getMonth(), now.getDate()); }

  function rangeDates() {
    if (state.range === "past") {
      var end = today();
      return { start: new Date(end.getFullYear() - 1, end.getMonth(), end.getDate()), end: end, label: "in the past 12 months" };
    }
    var year = Number(state.range);
    return { start: new Date(year, 0, 1), end: new Date(year, 11, 31), label: "in " + year };
  }

  // ---- Shades ----

  function quantile(sorted, q) {
    if (!sorted.length) return 0;
    var pos = (sorted.length - 1) * q, lo = Math.floor(pos), hi = Math.ceil(pos);
    return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
  }

  function buildThresholds() {
    var volumes = [], prs = [];
    Object.keys(days).forEach(function (key) {
      if (days[key].volume) volumes.push(days[key].volume);
      if (days[key].prs) prs.push(days[key].prs);
    });
    volumes.sort(function (a, b) { return a - b; });
    prs.sort(function (a, b) { return a - b; });
    // Workouts: 1, 2, 3, 4 or more. Volume and PRs: quarters of your training days, all time.
    thresholds.workouts = [1, 2, 3];
    thresholds.volume = [0.25, 0.5, 0.75].map(function (q) { return Math.round(quantile(volumes, q)); });
    thresholds.prs = [0.25, 0.5, 0.75].map(function (q) { return Math.round(quantile(prs, q)); });
  }

  function level(value, metric) {
    if (!value) return 0;
    var t = thresholds[metric];
    return 1 + (value > t[0] ? 1 : 0) + (value > t[1] ? 1 : 0) + (value > t[2] ? 1 : 0);
  }

  function shortNumber(v) {
    if (v >= 1000) return (v / 1000).toFixed(v >= 10000 ? 0 : 1).replace(/\.0$/, "") + "k";
    return String(Math.round(v));
  }

  function legendLabels(metric) {
    var t = thresholds[metric];
    if (metric === "workouts") return ["None", "1", "2", "3", "4+"];
    var fmt = metric === "volume" ? shortNumber : function (v) { return String(v); };
    return ["None", "≤ " + fmt(t[0]), "≤ " + fmt(t[1]), "≤ " + fmt(t[2]), "> " + fmt(t[2])];
  }

  // ---- Drawing ----

  function svgEl(tag, attrs, parent) {
    var node = document.createElementNS(SVG, tag);
    Object.keys(attrs).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(node);
    return node;
  }

  function emptyDay() { return { workouts: [], volume: 0, prs: 0 }; }

  function draw() {
    var range = rangeDates();
    var metric = METRICS[state.metric];
    var gridStart = addDays(range.start, -range.start.getDay()); // the Sunday on or before the start
    var weeks = Math.ceil((Math.round((range.end - gridStart) / DAY) + 1) / 7);
    var labelW = 32, top = 20, gap = 3, panelW = 270;
    var available = Math.max(els.map.parentNode.clientWidth, 760) - labelW - panelW - 4;
    var size = Math.max(10, Math.min(22, Math.floor(available / weeks) - gap));
    var step = size + gap;
    var gridW = labelW + weeks * step;
    var width = gridW + panelW, height = top + 7 * step;
    var todayIso = iso(today());

    els.map.replaceChildren();
    cells = [];
    current = -1;
    var svg = svgEl("svg", { viewBox: "0 0 " + width + " " + height, width: width, height: height, class: "heat-svg",
      role: "img", tabindex: "0",
      "aria-label": metric.label + " per day " + range.label + ". Use the arrow keys to move between days." }, els.map);

    ["Mon", "Wed", "Fri"].forEach(function (name, i) {
      svgEl("text", { x: 0, y: top + (1 + i * 2) * step + size - 2, class: "heat-axis" }, svg).textContent = name;
    });

    var lastMonth = -1;
    for (var d = new Date(range.start); d <= range.end; d = addDays(d, 1)) {
      var index = Math.round((d - gridStart) / DAY);
      var col = Math.floor(index / 7), row = index % 7;
      var x = labelW + col * step, y = top + row * step;
      if (d.getMonth() !== lastMonth && (row === 0 || d.getDate() === 1)) {
        // Label a month at its first full column, unless it would crowd the previous label.
        if (d.getDate() <= 7) {
          svgEl("text", { x: x, y: 12, class: "heat-axis" }, svg).textContent = d.toLocaleDateString(undefined, { month: "short" });
        }
        lastMonth = d.getMonth();
      }
      var key = iso(d);
      var info = days[key] || emptyDay();
      var future = key > todayIso;
      var lvl = future ? -1 : level(metric.value(info), state.metric);
      var rect = svgEl("rect", { x: x, y: y, width: size, height: size, rx: Math.min(3, size / 4),
        class: future ? "heat-cell heat-future" : "heat-cell heat-l" + lvl }, svg);
      cells.push({ key: key, info: info, x: x, y: y, future: future, rect: rect, col: col, row: row });
    }
    drawWeekdays(svg, range, gridW + 20, top, step, size);
    var focus = svgEl("rect", { width: size + 4, height: size + 4, rx: 4, class: "heat-focus", visibility: "hidden" }, svg);

    function at(event) {
      var box = svg.getBoundingClientRect();
      var px = (event.clientX - box.left) * (width / box.width), py = (event.clientY - box.top) * (height / box.height);
      var col = Math.floor((px - labelW) / step), row = Math.floor((py - top) / step);
      if (col < 0 || row < 0 || row > 6) return -1;
      for (var i = 0; i < cells.length; i++) if (cells[i].col === col && cells[i].row === row) return i;
      return -1;
    }
    function show(i) {
      current = i;
      if (i < 0) { hide(); return; }
      var c = cells[i];
      focus.setAttribute("x", c.x - 2); focus.setAttribute("y", c.y - 2);
      focus.setAttribute("visibility", "visible");
      tip(c, svg, width, size);
    }
    function hide() { focus.setAttribute("visibility", "hidden"); els.tooltip.hidden = true; }
    function open(i) {
      var c = cells[i];
      if (c && c.info.workouts.length) window.location.href = "/workouts/" + encodeURIComponent(c.info.workouts[0].id);
    }

    svg.addEventListener("mousemove", function (e) { var i = at(e); if (i !== current) show(i); });
    svg.addEventListener("mouseleave", function () { current = -1; hide(); });
    svg.addEventListener("click", function (e) { open(at(e)); });
    svg.addEventListener("blur", hide);
    svg.addEventListener("keydown", function (e) {
      var moves = { ArrowLeft: -7, ArrowRight: 7, ArrowUp: -1, ArrowDown: 1 };
      if (e.key === "Enter" && current >= 0) { open(current); return; }
      if (!(e.key in moves)) return;
      e.preventDefault();
      var start = current < 0 ? cells.length - 1 : current;
      while (start > 0 && cells[start].future) start--;
      var next = current < 0 ? start : Math.max(0, Math.min(cells.length - 1, current + moves[e.key]));
      show(next);
    });

    drawLegend();
    renderStats(range);
  }

  // ---- Each day of the week: total for the range and an average ----
  // Workouts are averaged over every such weekday in the range (how often you train on Sundays).
  // Volume and PRs are averaged over the Sundays you trained (what a Sunday workout day looks like).

  function weekdayStats(range) {
    var todayIso = iso(today());
    var rows = WEEKDAYS.map(function () { return { total: 0, days: 0, trained: 0 }; });
    var metric = METRICS[state.metric];
    for (var d = new Date(range.start); d <= range.end; d = addDays(d, 1)) {
      var key = iso(d);
      if (key > todayIso) break;
      var row = rows[d.getDay()];
      row.days++;
      if (days[key] && days[key].workouts.length) {
        row.trained++;
        row.total += metric.value(days[key]);
      }
    }
    var perTrained = state.metric !== "workouts";
    rows.forEach(function (r) {
      var over = perTrained ? r.trained : r.days;
      r.avg = over ? r.total / over : 0;
    });
    return rows;
  }

  function fmtValue(v, average) {
    // Averages keep one decimal (4.0k, not 4k) so the column lines up and reads evenly.
    if (state.metric === "volume") return average && v >= 1000 ? (v / 1000).toFixed(1) + "k" : shortNumber(v);
    return average ? v.toFixed(2) : H.fmtNumber(v);
  }

  function drawWeekdays(svg, range, x0, top, step, size) {
    var rows = weekdayStats(range);
    var max = Math.max.apply(null, rows.map(function (r) { return r.total; }));
    var min = Math.min.apply(null, rows.map(function (r) { return r.total; }));
    var g = svgEl("g", { class: "heat-week" }, svg);
    var barX = x0 + 34, barW = 66, totalX = barX + barW + 52, avgX = totalX + 98;
    svgEl("text", { x: totalX, y: 12, "text-anchor": "end", class: "heat-axis" }, g).textContent = "Total";
    var perTrained = state.metric !== "workouts";
    svgEl("text", { x: avgX, y: 12, "text-anchor": "end", class: "heat-axis" }, g).textContent = perTrained ? "Avg / day trained" : "Avg / day";
    var nouns = { workouts: ["workout", "workouts"], volume: ["lb", "lbs"], prs: ["PR", "PRs"] }[state.metric];
    rows.forEach(function (r, i) {
      var y = top + i * step;
      var mid = y + size / 2;
      var row = svgEl("g", { class: max && r.total === max ? "heat-week-row is-top" : max && r.total === min ? "heat-week-row is-low" : "heat-week-row" }, g);
      svgEl("title", {}, row).textContent = WEEKDAYS[i].long + "s: " + H.fmtNumber(r.total) + " " + nouns[r.total === 1 ? 0 : 1] +
        " over " + r.days + " " + WEEKDAYS[i].long + "s, trained on " + r.trained + ". Average " + fmtValue(r.avg, true) + " per " +
        (perTrained ? WEEKDAYS[i].long + " you trained." : WEEKDAYS[i].long + ".");
      svgEl("text", { x: x0, y: mid + 4, class: "heat-axis heat-week-day" }, row).textContent = WEEKDAYS[i].short;
      svgEl("rect", { x: barX, y: mid - 4, width: barW, height: 8, rx: 4, class: "heat-week-track" }, row);
      if (r.total > 0) {
        svgEl("rect", { x: barX, y: mid - 4, width: Math.max(4, (r.total / max) * barW), height: 8, rx: 4, class: "heat-week-bar" }, row);
      }
      svgEl("text", { x: totalX, y: mid + 4, "text-anchor": "end", class: "heat-week-total" }, row).textContent = fmtValue(r.total, false);
      svgEl("text", { x: avgX, y: mid + 4, "text-anchor": "end", class: "heat-week-avg" }, row).textContent = fmtValue(r.avg, true);
    });
  }

  function tip(c, svg, width, size) {
    var t = els.tooltip;
    t.replaceChildren();
    var head = document.createElement("div");
    head.className = "tip-date";
    head.textContent = parse(c.key).toLocaleDateString(undefined, { weekday: "long", year: "numeric", month: "long", day: "numeric" });
    t.appendChild(head);
    function row(value, label) {
      var line = document.createElement("div");
      line.className = "tip-row";
      var b = document.createElement("b"); b.textContent = value;
      var span = document.createElement("span"); span.textContent = label;
      line.appendChild(b); line.appendChild(span);
      t.appendChild(line);
    }
    if (c.future) {
      row("", "Still to come");
    } else if (!c.info.workouts.length) {
      row("", "Rest day");
    } else {
      var n = c.info.workouts.length;
      row(String(n), n === 1 ? "workout" : "workouts");
      row(H.fmtNumber(c.info.volume), "lbs volume");
      row(String(c.info.prs), c.info.prs === 1 ? "PR set" : "PRs set");
      c.info.workouts.slice(0, 4).forEach(function (w) {
        var line = document.createElement("div");
        line.className = "tip-name";
        line.textContent = w.name || "Workout";
        t.appendChild(line);
      });
    }
    t.hidden = false;
    var box = svg.getBoundingClientRect();
    var scale = box.width / width;
    var left = box.left + window.scrollX + (c.x + size) * scale + 10;
    if (left + t.offsetWidth > window.scrollX + document.documentElement.clientWidth - 8) left -= t.offsetWidth + size * scale + 20;
    t.style.left = left + "px";
    t.style.top = (box.top + window.scrollY + c.y * scale - 10) + "px";
  }

  function drawLegend() {
    els.legend.replaceChildren();
    var less = document.createElement("span");
    less.className = "heat-legend-end";
    less.textContent = "Less";
    els.legend.appendChild(less);
    legendLabels(state.metric).forEach(function (label, i) {
      var item = document.createElement("span");
      item.className = "heat-legend-item";
      var swatch = document.createElementNS(SVG, "svg");
      swatch.setAttribute("viewBox", "0 0 12 12");
      swatch.setAttribute("class", "heat-swatch");
      svgEl("rect", { width: 12, height: 12, rx: 3, class: "heat-cell heat-l" + i }, swatch);
      var text = document.createElement("small");
      text.textContent = label;
      item.appendChild(swatch);
      item.appendChild(text);
      els.legend.appendChild(item);
    });
    var more = document.createElement("span");
    more.className = "heat-legend-end";
    more.textContent = "More";
    els.legend.appendChild(more);
  }

  // ---- Totals for the range ----

  function kpi(label, value, note) {
    var card = document.createElement("div");
    card.className = "kpi";
    var span = document.createElement("span"); span.textContent = label;
    var b = document.createElement("b"); b.textContent = value;
    card.appendChild(span); card.appendChild(b);
    if (note) { var small = document.createElement("small"); small.textContent = note; card.appendChild(small); }
    return card;
  }

  function renderStats(range) {
    var todayIso = iso(today());
    var workouts = 0, volume = 0, prs = 0, active = 0, longest = 0, run = 0, best = null, elapsed = 0;
    var metric = METRICS[state.metric];
    for (var d = new Date(range.start); d <= range.end; d = addDays(d, 1)) {
      var key = iso(d);
      if (key > todayIso) break;
      elapsed++;
      var info = days[key];
      if (info && info.workouts.length) {
        active++; run++;
        longest = Math.max(longest, run);
        workouts += info.workouts.length; volume += info.volume; prs += info.prs;
        var v = metric.value(info);
        if (!best || v > best.value) best = { key: key, value: v };
      } else {
        run = 0;
      }
    }
    var weeks = elapsed / 7;
    var headlines = {
      workouts: H.fmtNumber(workouts) + (workouts === 1 ? " workout " : " workouts ") + range.label,
      volume: H.fmtNumber(volume) + " lbs lifted " + range.label,
      prs: H.fmtNumber(prs) + (prs === 1 ? " PR set " : " PRs set ") + range.label
    };
    els.headline.textContent = headlines[state.metric];
    if (!els.kpis) return;
    var bestText = best ? (state.metric === "volume" ? H.fmtNumber(best.value) + " lbs" :
      best.value + (state.metric === "prs" ? (best.value === 1 ? " PR" : " PRs") : (best.value === 1 ? " workout" : " workouts"))) : "—";
    els.kpis.replaceChildren(
      kpi("Days trained", H.fmtNumber(active), elapsed ? Math.round((active / elapsed) * 100) + "% of days" : ""),
      kpi("Workouts", H.fmtNumber(workouts), weeks ? (workouts / weeks).toFixed(1) + " a week" : ""),
      kpi("Volume (lbs)", H.fmtNumber(volume), workouts ? "avg " + H.fmtNumber(volume / workouts) + " per workout" : ""),
      kpi("PRs set", H.fmtNumber(prs), workouts ? (prs / workouts).toFixed(1) + " per workout" : ""),
      kpi("Longest run", longest + (longest === 1 ? " day" : " days"), "training days in a row"),
      kpi("Best day", bestText, best ? H.fmtDate(best.key) : "")
    );
  }

  // ---- Controls ----

  function renderYears() {
    if (!els.years) return;
    els.years.replaceChildren();
    var options = [["past", "Past 12 months"]];
    for (var y = new Date().getFullYear(); y >= firstYear; y--) options.push([String(y), String(y)]);
    options.forEach(function (opt) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "heat-year";
      button.textContent = opt[1];
      button.setAttribute("aria-pressed", String(state.range === opt[0]));
      button.addEventListener("click", function () { state.range = opt[0]; update(); });
      els.years.appendChild(button);
    });
  }

  function update() {
    els.card.setAttribute("data-metric", state.metric);
    metricButtons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-metric") === state.metric)); });
    renderYears();
    draw();
    if (compact) return;
    var params = new URLSearchParams();
    if (state.range !== "past") params.set("y", state.range);
    if (state.metric !== "workouts") params.set("m", state.metric);
    var query = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (query ? "?" + query : ""));
  }

  metricButtons.forEach(function (b) {
    b.addEventListener("click", function () { state.metric = b.getAttribute("data-metric"); update(); });
  });

  var resizeTimer = null;
  window.addEventListener("resize", function () {
    if (els.body.hidden) return;
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(draw, 150);
  });

  function readUrl() {
    var params = new URLSearchParams(window.location.search);
    if (/^\d{4}$/.test(params.get("y") || "")) state.range = params.get("y");
    if (METRICS[params.get("m")]) state.metric = params.get("m");
  }

  function start(force) {
    els.loading.hidden = false;
    els.error.hidden = true;
    if (els.reload) els.reload.disabled = true;
    H.load(app.getAttribute("data-user"), force, app.getAttribute("data-version")).then(function (data) {
      days = {};
      firstYear = new Date().getFullYear();
      data.workouts.forEach(function (w) {
        if (!w.date) return;
        var info = days[w.date] = days[w.date] || emptyDay();
        info.workouts.push(w);
        info.volume += w.volume || 0;
        info.prs += (w.prs || []).length;
        firstYear = Math.min(firstYear, Number(w.date.slice(0, 4)));
      });
      if (state.range !== "past" && (Number(state.range) < firstYear || Number(state.range) > new Date().getFullYear())) state.range = "past";
      buildThresholds();
      if (els.summary) els.summary.textContent = H.fmtNumber(data.workouts.length) + " workouts since " + firstYear + ".";
      els.body.hidden = false;
      update();
    }).catch(function (error) {
      els.error.textContent = error.message;
      els.error.hidden = false;
      if (els.summary) els.summary.textContent = "We couldn't load your workouts.";
    }).finally(function () {
      els.loading.hidden = true;
      if (els.reload) els.reload.disabled = false;
    });
  }

  if (els.reload) els.reload.addEventListener("click", function () { start(true); });
  if (!compact) readUrl();
  start(false);
})();

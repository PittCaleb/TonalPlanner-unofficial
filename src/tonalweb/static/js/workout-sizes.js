// Workout sizes, on the Volume page: how many workouts fall in each range of pounds lifted, for the milestone in
// progress, any earlier one, or every workout. volume.js calls draw() once it has the history and the milestones.
(function () {
  "use strict";

  // The workouts behind each milestone, newest first, then all of them. A workout that crosses a milestone belongs to
  // the one it finished, as in the milestones table.
  function brackets(entries, milestones, step) {
    var out = [], start = 0, from = 0;
    function add(to, end, current) {
      if (end > start) out.unshift({ key: String(to), from: from, to: to, current: current, workouts: entries.slice(start, end) });
      start = end; from = to;
    }
    milestones.forEach(function (ms) { add(ms.target, ms.entry.index + 1, false); });
    add(from + step, entries.length, true);
    out.push({ key: "all", workouts: entries });
    return out;
  }

  // How many workouts fall in each group of `size` lbs, from 0 up to the group holding `max`.
  function groups(workouts, size, max) {
    var counts = [];
    for (var i = 0; i <= Math.floor(max / size); i++) counts.push(0);
    workouts.forEach(function (w) { counts[Math.floor(w.vol / size)]++; });
    return counts;
  }

  function summary(workouts) {
    var vols = workouts.map(function (w) { return w.vol; }).sort(function (a, b) { return a - b; });
    var n = vols.length, mid = Math.floor(n / 2);
    return {
      count: n,
      median: n % 2 ? vols[mid] : (vols[mid - 1] + vols[mid]) / 2,
      average: vols.reduce(function (a, v) { return a + v; }, 0) / n,
      biggest: vols[n - 1]
    };
  }

  window.TonalWebSizes = { brackets: brackets, groups: groups, summary: summary, draw: function () {} };

  var svg = window.document && document.getElementById("sizes-chart");
  if (!svg) return;

  var SVG = "http://www.w3.org/2000/svg";
  var H = window.TonalWebHistory;
  var wrap = svg.parentNode;
  var picker = document.getElementById("sizes-bracket");
  var buttons = document.getElementById("sizes-groups");
  var kpis = document.getElementById("sizes-kpis");
  var tooltip = document.getElementById("sizes-tooltip");
  var list = [], chosen = null, size = 2000, max = 0, geom = null, hover = -1;

  function fmt(n) { return H.fmtNumber(n); }
  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function svgEl(tag, attrs, parent) {
    var node = document.createElementNS(SVG, tag);
    Object.keys(attrs).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    parent.appendChild(node);
    return node;
  }
  function label(b) {
    if (b.key === "all") return "All workouts";
    return fmt(b.from) + " to " + fmt(b.to) + " lbs" + (b.current ? " (in progress)" : "");
  }
  function range(i) { return fmt(i * size) + "\u2013" + fmt((i + 1) * size - 1) + " lbs"; }
  function workouts(n) { return fmt(n) + (n === 1 ? " workout" : " workouts"); }
  function picked() { return list.filter(function (b) { return b.key === chosen; })[0] || list[0]; }

  function drawKpis(s) {
    kpis.replaceChildren();
    [["Workouts", s.count], ["Median (lbs)", s.median], ["Average (lbs)", s.average], ["Biggest (lbs)", s.biggest]].forEach(function (k) {
      var card = el("div", "kpi");
      card.appendChild(el("span", null, k[0]));
      card.appendChild(el("b", null, fmt(k[1])));
      kpis.appendChild(card);
    });
  }

  function drawChart() {
    var b = picked();
    if (!b) return;
    hide();
    // Every bracket runs to your biggest workout ever, so they line up with each other; the height fits the one shown.
    var counts = groups(b.workouts, size, max), top = Math.max.apply(null, counts);
    var W = Math.max(280, wrap.clientWidth), Ht = W < 600 ? 240 : 300, m = { l: 44, r: 16, t: 24, b: 44 };
    var slot = (W - m.l - m.r) / counts.length;
    var step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500].filter(function (s) { return top / s <= 5; })[0] || Math.ceil(top / 5);
    var high = Math.ceil(top / step) * step;
    function X(i) { return m.l + i * slot; }
    function Y(v) { return Ht - m.b - v / high * (Ht - m.t - m.b); }

    svg.setAttribute("viewBox", "0 0 " + W + " " + Ht);
    svg.setAttribute("width", W);
    svg.setAttribute("height", Ht);
    svg.replaceChildren();
    var grid = svgEl("g", { "class": "score-grid" }, svg);
    for (var v = 0; v <= high; v += step) {
      svgEl("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v) }, grid);
      svgEl("text", { x: m.l - 8, y: Y(v) + 4, "text-anchor": "end" }, grid).textContent = fmt(v);
    }
    // The edges between groups, as many as fit.
    var every = [1, 2, 5, 10, 20, 50].filter(function (n) { return n * slot >= 34; })[0] || 100;
    for (var i = 0; i <= counts.length; i += every) {
      svgEl("text", { x: X(i), y: Ht - m.b + 18, "text-anchor": "middle" }, grid).textContent = i ? i * size / 1000 + "k" : "0";
    }
    svgEl("text", { x: m.l + (W - m.l - m.r) / 2, y: Ht - 6, "text-anchor": "middle" }, grid).textContent = "Lbs lifted in the workout";

    var gap = slot > 8 ? 2 : 1;
    var bars = counts.map(function (n, at) {
      if (!n) return null;
      var bar = svgEl("rect", { x: X(at) + gap / 2, y: Y(n), width: slot - gap, height: Y(0) - Y(n), rx: Math.min(3, slot / 4),
        "class": "sizes-bar" }, svg);
      if (slot >= 20) svgEl("text", { x: X(at) + slot / 2, y: Y(n) - 6, "text-anchor": "middle", "class": "sizes-count" }, svg).textContent = fmt(n);
      return bar;
    });
    svgEl("rect", { x: m.l, y: m.t, width: W - m.l - m.r, height: Ht - m.t - m.b, "class": "chart-hit" }, svg);

    var busiest = counts.indexOf(top);
    svg.setAttribute("aria-label", "Workout sizes, " + label(b) + ": " + workouts(b.workouts.length) + ", most often " + range(busiest) +
      " (" + workouts(top) + "). Use the arrow keys to step through the groups.");
    geom = { counts: counts, bars: bars, X: X, Y: Y, slot: slot, left: m.l, total: b.workouts.length };
  }

  function show(i) {
    hide();
    if (!geom || i < 0 || i >= geom.counts.length) return;
    hover = i;
    var n = geom.counts[i];
    if (geom.bars[i]) geom.bars[i].classList.add("is-on");
    tooltip.replaceChildren(el("div", "tip-date", range(i)));
    var row = el("div", "tip-row");
    row.appendChild(el("b", null, workouts(n)));
    if (n) row.appendChild(el("span", null, (n / geom.total < 0.01 ? "under 1" : Math.round(n / geom.total * 100)) + "%"));
    tooltip.appendChild(row);
    tooltip.hidden = false;
    var left = geom.X(i) + geom.slot + 6;
    if (left + tooltip.offsetWidth > wrap.clientWidth) left = geom.X(i) - tooltip.offsetWidth - 6;
    tooltip.style.left = Math.max(0, left) + "px";
    tooltip.style.top = Math.max(0, Math.min(geom.Y(n), geom.Y(0) - tooltip.offsetHeight)) + "px";
  }

  function hide() {
    if (geom && geom.bars[hover]) geom.bars[hover].classList.remove("is-on");
    hover = -1;
    tooltip.hidden = true;
  }

  function redraw() {
    var b = picked();
    if (!b) return;
    drawKpis(summary(b.workouts));
    drawChart();
  }

  function at(event) {
    var r = svg.getBoundingClientRect();
    return Math.floor((event.clientX - r.left - geom.left) / geom.slot);
  }
  svg.addEventListener("pointermove", function (event) { if (geom) show(at(event)); });
  svg.addEventListener("pointerdown", function (event) { if (geom) show(at(event)); });
  svg.addEventListener("pointerleave", function (event) { if (event.pointerType === "mouse") hide(); });
  svg.addEventListener("blur", hide);
  svg.addEventListener("keydown", function (event) {
    if (!geom) return;
    var last = geom.counts.length - 1;
    if (event.key === "ArrowRight") show(Math.min(last, hover + 1));
    else if (event.key === "ArrowLeft") show(hover < 0 ? last : Math.max(0, hover - 1));
    else if (event.key === "Escape") hide();
    else return;
    event.preventDefault();
  });

  picker.addEventListener("change", function () { chosen = picker.value; redraw(); });
  buttons.addEventListener("click", function (event) {
    var button = event.target.closest("[data-size]");
    if (!button) return;
    size = Number(button.getAttribute("data-size"));
    Array.prototype.forEach.call(buttons.querySelectorAll("[data-size]"), function (b) {
      b.setAttribute("aria-pressed", b === button ? "true" : "false");
    });
    drawChart();
  });
  var timer = 0;
  window.addEventListener("resize", function () {
    window.clearTimeout(timer);
    timer = window.setTimeout(drawChart, 120);
  });

  // A reload keeps the bracket that's picked.
  window.TonalWebSizes.draw = function (entries, milestones, step) {
    list = brackets(entries, milestones, step);
    max = entries.reduce(function (a, w) { return Math.max(a, w.vol); }, 0);
    picker.replaceChildren();
    list.forEach(function (b) {
      var option = el("option", null, label(b));
      option.value = b.key;
      picker.appendChild(option);
    });
    chosen = picked().key;
    picker.value = chosen;
    redraw();
  };
})();

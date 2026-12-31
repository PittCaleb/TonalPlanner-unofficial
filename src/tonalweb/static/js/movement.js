// One movement: headline numbers, charts over time, and every session.
(function () {
  "use strict";

  var H = window.TonalWebHistory;
  var app = document.getElementById("movement-app");
  if (!app || !H) return;

  var SVG = "http://www.w3.org/2000/svg";
  var userId = app.getAttribute("data-user");
  var dataVersion = app.getAttribute("data-version");
  var movementId = app.getAttribute("data-movement");
  var els = {
    name: document.getElementById("movement-name"),
    loading: document.getElementById("history-loading"),
    error: document.getElementById("history-error"),
    never: document.getElementById("never-done"),
    history: document.getElementById("movement-history"),
    kpis: document.getElementById("movement-kpis"),
    range: document.getElementById("range"),
    sessionsTable: document.getElementById("sessions-table"),
    sessionsBody: document.querySelector("#sessions-table tbody"),
    tooltip: document.getElementById("chart-tooltip")
  };

  var allSessions = [];
  var timed = false;   // done for time, not reps (planks, marches): it has a time, but no reps, volume or 1RM
  var range = "all";
  var sessionSort = { index: 0, dir: "desc" };

  // Keep the table's filters when going back.
  var back = document.getElementById("back-link");
  if (back && document.referrer) {
    try {
      var ref = new URL(document.referrer);
      if (ref.origin === window.location.origin && ref.pathname === "/movements") back.href = "/movements" + ref.search;
    } catch (e) { /* ignore */ }
  }

  function el(tag, attrs, parent) {
    var node = document.createElementNS(SVG, tag);
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(node);
    return node;
  }

  function dayNumber(iso) {
    var p = iso.split("-");
    return Date.UTC(Number(p[0]), Number(p[1]) - 1, Number(p[2])) / 86400000;
  }

  // Round tick values from lo to at least hi. Bars always start at zero; lines may start higher.
  // steps: the step sizes to pick from, for measures that don't count in tens.
  function niceTicks(lo, hi, count, steps) {
    if (!(hi > lo)) { hi = lo + 1; }
    var raw = (hi - lo) / count;
    var magnitude = Math.pow(10, Math.floor(Math.log10(raw)));
    var step = [1, 2, 2.5, 5, 10].map(function (m) { return m * magnitude; }).find(function (s) { return s >= raw; });
    step = (steps || []).find(function (s) { return s >= raw; }) || step;
    var start = Math.floor(lo / step) * step;
    var ticks = [];
    for (var v = start; v < hi + step * 0.999; v += step) ticks.push(Math.round(v * 1000) / 1000);
    return ticks;
  }

  function shortTick(value) {
    if (value >= 10000) return Math.round(value / 1000) + "k";
    if (value >= 1000) return (value / 1000).toFixed(1).replace(/\.0$/, "") + "k";
    return String(Math.round(value * 10) / 10);
  }

  // ---- Charts: time on x, one measure on y, crosshair + tooltip on hover and keyboard ----

  function drawChart(container, sessions, spec) {
    container.replaceChildren();
    var width = Math.max(container.clientWidth, 280);
    var height = 220;
    var pad = { top: 12, right: 14, bottom: 28, left: 44 };
    var innerW = width - pad.left - pad.right;
    var innerH = height - pad.top - pad.bottom;
    var points = sessions.filter(function (s) { return spec.value(s) !== null; });

    var svg = el("svg", { viewBox: "0 0 " + width + " " + height, width: width, height: height, role: "img",
      "aria-label": spec.label + ", " + points.length + " sessions", tabindex: "0", class: "chart-svg" }, container);

    if (!points.length) {
      var t = el("text", { x: width / 2, y: height / 2, class: "chart-empty", "text-anchor": "middle" }, svg);
      t.textContent = "No sessions in this range";
      return;
    }

    var days = points.map(function (s) { return dayNumber(s.date); });
    var minDay = days[0], maxDay = days[days.length - 1];
    if (maxDay - minDay < 6) { minDay -= 3; maxDay += 3; }
    var values = [];
    points.forEach(function (s) { values.push(spec.value(s)); if (spec.ref) values.push(spec.ref(s)); });
    var maxValue = Math.max.apply(null, values);
    var minValue = Math.min.apply(null, values);
    var lo = spec.kind === "bar" ? 0 : Math.max(0, minValue - (maxValue - minValue) * 0.15 - maxValue * 0.02);
    var ticks = niceTicks(lo, maxValue, 4, spec.steps);
    var bottom = ticks[0], top = ticks[ticks.length - 1];

    function x(day) { return pad.left + ((day - minDay) / (maxDay - minDay)) * innerW; }
    function y(value) { return pad.top + innerH - ((value - bottom) / (top - bottom)) * innerH; }

    // Recessive grid and y labels.
    var grid = el("g", { class: "chart-grid-lines" }, svg);
    ticks.forEach(function (tick) {
      el("line", { x1: pad.left, x2: width - pad.right, y1: y(tick), y2: y(tick) }, grid);
      var label = el("text", { x: pad.left - 8, y: y(tick) + 4, "text-anchor": "end", class: "chart-axis" }, svg);
      label.textContent = tick && spec.tick ? spec.tick(tick) : shortTick(tick);
    });

    // A few date labels along the bottom.
    var labelCount = Math.max(2, Math.min(6, Math.floor(innerW / 110)));
    for (var i = 0; i < labelCount; i++) {
      var day = minDay + ((maxDay - minDay) * i) / (labelCount - 1);
      var date = new Date(day * 86400000);
      var text = el("text", { x: x(day), y: height - 8, class: "chart-axis",
        "text-anchor": i === 0 ? "start" : i === labelCount - 1 ? "end" : "middle" }, svg);
      text.textContent = date.toLocaleDateString(undefined, maxDay - minDay < 200
        ? { month: "short", day: "numeric", timeZone: "UTC" }
        : { month: "short", year: "2-digit", timeZone: "UTC" });
    }

    if (spec.kind === "bar") {
      var barWidth = Math.max(2, Math.min(10, innerW / points.length - 2));
      var base = y(bottom);
      points.forEach(function (s, idx) {
        var h = Math.max(1, y(bottom) - y(spec.value(s)));
        var bx = x(days[idx]) - barWidth / 2;
        var r = Math.min(4, barWidth / 2, h);
        // Rounded top, square base on the axis.
        el("path", { class: "chart-bar", d:
          "M" + bx + "," + base + "V" + (base - h + r) + "Q" + bx + "," + (base - h) + " " + (bx + r) + "," + (base - h) +
          "H" + (bx + barWidth - r) + "Q" + (bx + barWidth) + "," + (base - h) + " " + (bx + barWidth) + "," + (base - h + r) +
          "V" + base + "Z" }, svg);
      });
    } else {
      if (spec.ref) {
        var refPath = points.map(function (s, idx) {
          return (idx ? "H" + x(days[idx]) + "V" : "M" + x(days[idx]) + ",") + y(spec.ref(s));
        }).join("");
        el("path", { d: refPath, class: "chart-ref" }, svg);
      }
      var linePath = points.map(function (s, idx) { return (idx ? "L" : "M") + x(days[idx]) + "," + y(spec.value(s)); }).join("");
      el("path", { d: linePath, class: "chart-line" }, svg);
      if (points.length <= 80) {
        points.forEach(function (s, idx) {
          el("circle", { cx: x(days[idx]), cy: y(spec.value(s)), r: 4, class: "chart-dot" }, svg);
        });
      }
    }

    // Hover layer.
    var cross = el("line", { y1: pad.top, y2: pad.top + innerH, class: "chart-cross", visibility: "hidden" }, svg);
    var focusDot = el("circle", { r: 6, class: "chart-focus", visibility: "hidden" }, svg);
    var hit = el("rect", { x: pad.left, y: pad.top, width: innerW, height: innerH, class: "chart-hit" }, svg);
    var active = -1;

    function show(idx) {
      active = idx;
      var s = points[idx];
      var px = x(days[idx]);
      cross.setAttribute("x1", px); cross.setAttribute("x2", px); cross.setAttribute("visibility", "visible");
      focusDot.setAttribute("cx", px); focusDot.setAttribute("cy", y(spec.value(s))); focusDot.setAttribute("visibility", "visible");

      var tip = els.tooltip;
      tip.replaceChildren();
      var head = document.createElement("div");
      head.className = "tip-date";
      head.textContent = H.fmtDate(s.date, true);
      tip.appendChild(head);
      spec.rows(s).forEach(function (r) {
        var line = document.createElement("div");
        line.className = "tip-row";
        var value = document.createElement("b");
        value.textContent = r[0];
        var name = document.createElement("span");
        name.textContent = r[1];
        line.appendChild(value); line.appendChild(name);
        tip.appendChild(line);
      });
      tip.hidden = false;
      var box = svg.getBoundingClientRect();
      var scale = box.width / width;
      var left = box.left + window.scrollX + px * scale + 14;
      if (left + tip.offsetWidth > window.scrollX + document.documentElement.clientWidth - 8) left -= tip.offsetWidth + 28;
      tip.style.left = left + "px";
      tip.style.top = (box.top + window.scrollY + pad.top * scale) + "px";
    }

    function hide() {
      active = -1;
      cross.setAttribute("visibility", "hidden");
      focusDot.setAttribute("visibility", "hidden");
      els.tooltip.hidden = true;
    }

    function nearest(clientX) {
      var box = svg.getBoundingClientRect();
      var px = (clientX - box.left) * (width / box.width);
      var best = 0, bestDist = Infinity;
      days.forEach(function (d, idx) {
        var dist = Math.abs(x(d) - px);
        if (dist < bestDist) { bestDist = dist; best = idx; }
      });
      return best;
    }

    hit.addEventListener("pointermove", function (e) { show(nearest(e.clientX)); });
    hit.addEventListener("pointerleave", hide);
    svg.addEventListener("focus", function () { show(active >= 0 ? active : points.length - 1); });
    svg.addEventListener("blur", hide);
    svg.addEventListener("keydown", function (e) {
      if (e.key === "ArrowLeft") { show(Math.max(0, active - 1)); e.preventDefault(); }
      else if (e.key === "ArrowRight") { show(Math.min(points.length - 1, active + 1)); e.preventDefault(); }
      else if (e.key === "Escape") hide();
    });
  }

  // ---- Headline numbers ----

  function kpi(label, value, note) {
    var card = document.createElement("div");
    card.className = "kpi";
    var span = document.createElement("span"); span.textContent = label;
    var b = document.createElement("b"); b.textContent = value;
    card.appendChild(span); card.appendChild(b);
    if (note) { var small = document.createElement("small"); small.textContent = note; card.appendChild(small); }
    return card;
  }

  function renderKpis(sessions) {
    var cards = [];
    var volume = 0, reps = 0, seconds = 0, best = null, heaviest = null;
    sessions.forEach(function (s) {
      volume += s.volume; reps += s.reps; seconds += s.seconds || 0;
      if (!best || s.best1rm > best.best1rm) best = s;
      if (!heaviest || s.maxWeight > heaviest.maxWeight) heaviest = s;
    });
    var last = sessions[sessions.length - 1];
    cards.push(kpi("Sessions", H.fmtNumber(sessions.length),
      sessions.length ? H.fmtDate(sessions[0].date) + " – " + H.fmtDate(last.date) : ""));
    if (timed) {
      var longest = sessions.reduce(function (most, s) { return !most || s.seconds > most.seconds ? s : most; }, null);
      cards.push(kpi("Heaviest weight", heaviest && heaviest.maxWeight ? H.fmtNumber(heaviest.maxWeight, 1) : "—",
        heaviest && heaviest.maxWeight ? H.fmtDate(heaviest.date) : ""));
      cards.push(kpi("Total time", H.fmtClock(seconds)));
      cards.push(kpi("Longest session", H.fmtClock(longest && longest.seconds),
        longest && longest.seconds ? H.fmtDate(longest.date) : ""));
      els.kpis.replaceChildren.apply(els.kpis, cards);
      return;
    }
    cards.push(kpi("Best 1RM", best && best.best1rm ? H.fmtNumber(best.best1rm, 1) : "—",
      best && best.best1rm ? H.fmtDate(best.date) : ""));
    // The latest session with a real 1RM: not recovery mode, which is light on purpose, and not one that has none.
    var lastReal = sessions.filter(function (s) { return s.best1rm > 0 && !s.recovery; }).pop();
    var lastNote = "";
    if (lastReal) {
      var pct = Math.round(((best.best1rm - lastReal.best1rm) / best.best1rm) * 100);
      lastNote = (pct <= 0 ? "a personal best" : pct + "% under your best") +
        (lastReal === last ? "" : " · " + H.fmtDate(lastReal.date));
    }
    cards.push(kpi("Last 1RM", lastReal ? H.fmtNumber(lastReal.best1rm, 1) : "—", lastNote));
    cards.push(kpi("Heaviest weight", heaviest && heaviest.maxWeight ? H.fmtNumber(heaviest.maxWeight, 1) : "—",
      heaviest && heaviest.maxWeight ? H.fmtDate(heaviest.date) : ""));
    cards.push(kpi("Total volume (lbs)", volume ? H.fmtNumber(volume) : "—"));
    cards.push(kpi("Total reps", H.fmtNumber(reps)));
    els.kpis.replaceChildren.apply(els.kpis, cards);
  }

  // ---- Sessions table ----

  var MODE_NAMES = { W: "Warm-up", D: "Drop set", SF: "Smart Flex", E: "Eccentric", C: "Chains", R: "Recovery mode",
    ERR: "Likely a Tonal error: one side was logged with both sides' reps, so no true 1RM could be calculated" };

  // The weight dialed in (not the heaviest, which adds what Eccentric, Chains or Smart Flex put on top). Older
  // history rows without a base weight fall back to the heaviest weight less that extra.
  function baseWeight(set) {
    return set[5] || Math.max(0, (set[1] || 0) - (set[3] || 0));
  }

  // Each set as "10 @ 80" plus small mode badges, e.g. "8 @ 60 E", separated by commas.
  function setListCell(sets) {
    var wrap = document.createDocumentFragment();
    if (!Array.isArray(sets)) return wrap;
    sets.forEach(function (set, idx) {
      if (!H.setDone(set)) return;
      var reps = set[0], weight = baseWeight(set), modes = set[2] || [];
      if (wrap.childNodes.length) wrap.appendChild(document.createTextNode(", "));
      var span = document.createElement("span");
      span.className = "set" + (modes.indexOf("W") >= 0 ? " set-warmup" : "");
      var text = H.repsText(set) + (weight ? " @ " + Math.round(weight) : "");
      span.appendChild(document.createTextNode(text));
      modes.forEach(function (code) {
        var badge = document.createElement("span");
        badge.className = "mode mode-" + code.toLowerCase();
        badge.textContent = code;
        span.appendChild(badge);
      });
      var title = "Set " + (idx + 1) + ": " + (reps ? reps + " reps" : H.repsText(set)) +
        (weight ? " at " + H.fmtNumber(weight, 1) + " lbs" : "");
      if (modes.length) title += " · " + modes.map(function (m) { return MODE_NAMES[m] || m; }).join(", ");
      span.title = title;
      wrap.appendChild(span);
    });
    return wrap;
  }

  // The all-time best session for 1RM and for volume (the first one, if tied), whatever range is shown.
  function allTimePrs() {
    var prs = { best1rm: null, volume: null };
    allSessions.forEach(function (s) {
      if (s.best1rm > 0 && (!prs.best1rm || s.best1rm > prs.best1rm.best1rm)) prs.best1rm = s;
      if (s.volume > 0 && (!prs.volume || s.volume > prs.volume.volume)) prs.volume = s;
    });
    return prs;
  }

  function withPr(text, isPr, title) {
    if (!isPr) return text;
    var wrap = document.createDocumentFragment();
    var badge = document.createElement("span");
    badge.className = "delta delta-pr";
    badge.textContent = "PR";
    badge.title = title;
    wrap.appendChild(badge);
    wrap.appendChild(document.createTextNode(" " + text));
    return wrap;
  }

  function renderSessions(sessions) {
    var keys = ["date", "time", "activityId", "sets", "reps", "volume", "maxWeight", "best1rm", "setList", "pr", "recovery", "seconds"];
    var key = keys[sessionSort.index];
    var rows = sessions.slice().sort(function (a, b) {
      var r = key === "date" ? (a.date + a.time).localeCompare(b.date + b.time) : a[key] - b[key];
      return sessionSort.dir === "asc" ? r : -r;
    });
    var prs = allTimePrs();
    var fragment = document.createDocumentFragment();
    rows.forEach(function (s) {
      var tr = document.createElement("tr");
      if (s === prs.best1rm) tr.className = "row-pr";
      var volume = withPr(s.volume ? H.fmtNumber(s.volume) : "—", s === prs.volume, "Volume PR: your biggest session");
      var best = withPr(s.best1rm ? H.fmtNumber(s.best1rm, 1) : "—", s === prs.best1rm, "1RM PR: your best estimated 1RM");
      var dateLink = document.createElement("a");
      dateLink.href = "/workouts/" + encodeURIComponent(s.activityId);
      dateLink.textContent = H.fmtDate(s.date);
      dateLink.title = "Open this workout";
      var heaviest = [s.maxWeight ? H.fmtNumber(s.maxWeight, 1) : "—", "col-num"];
      [[dateLink, ""], [H.fmtNumber(s.sets), "col-num"], [setListCell(s.setList), "col-perset"]].concat(
        timed ? [heaviest, [H.fmtClock(s.seconds), "col-num"]] : [[volume, "col-num"], heaviest, [best, "col-num"]]
      ).forEach(function (c) {
        var td = document.createElement("td");
        if (c[0] instanceof Node) td.appendChild(c[0]); else td.textContent = c[0];
        if (c[1]) td.className = c[1];
        tr.appendChild(td);
      });
      fragment.appendChild(tr);
    });
    els.sessionsBody.replaceChildren(fragment);
    document.getElementById("err-key").hidden = !els.sessionsBody.querySelector(".mode-err");
    els.sessionsTable.querySelectorAll("th[data-sort]").forEach(function (th) {
      var idx = Number(th.getAttribute("data-sort"));
      th.setAttribute("aria-sort", idx === sessionSort.index ? (sessionSort.dir === "asc" ? "ascending" : "descending") : "none");
    });
  }

  els.sessionsTable.querySelectorAll("th[data-sort]").forEach(function (th) {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "sort-button";
    while (th.firstChild) button.appendChild(th.firstChild);
    th.appendChild(button);
    button.addEventListener("click", function () {
      var idx = Number(th.getAttribute("data-sort"));
      if (sessionSort.index === idx) sessionSort.dir = sessionSort.dir === "asc" ? "desc" : "asc";
      else { sessionSort.index = idx; sessionSort.dir = "desc"; }
      renderSessions(inRange());
    });
  });

  // ---- Putting it together ----

  function inRange() {
    var start = H.windowStart(range);
    return allSessions.filter(function (s) { return !start || s.date >= start; });
  }

  function renderAll() {
    var sessions = inRange();
    var bestSoFar = 0;
    allSessions.forEach(function (s) { bestSoFar = Math.max(bestSoFar, s.best1rm || 0); s.bestSoFar = bestSoFar; });

    renderKpis(sessions);
    drawChart(document.getElementById("chart-1rm"), sessions, {
      label: "Estimated 1RM per session", kind: "line",
      value: function (s) { return s.best1rm > 0 ? s.best1rm : null; },
      ref: function (s) { return s.bestSoFar; },
      rows: function (s) { return [[H.fmtNumber(s.best1rm, 1), "session best 1RM"], [H.fmtNumber(s.bestSoFar, 1), "best so far"]]; }
    });
    drawChart(document.getElementById("chart-volume"), sessions, {
      label: "Volume per session", kind: "bar",
      value: function (s) { return s.volume; },
      rows: function (s) { return [[H.fmtNumber(s.volume) + " lbs", "volume"], [s.sets + " sets · " + s.reps + " reps", ""]]; }
    });
    drawChart(document.getElementById("chart-weight"), sessions, {
      label: "Heaviest weight per session", kind: "line",
      value: function (s) { return s.maxWeight > 0 ? s.maxWeight : null; },
      rows: function (s) { return [[H.fmtNumber(s.maxWeight, 1) + " lbs", "heaviest weight"]]; }
    });
    drawChart(document.getElementById("chart-reps"), sessions, {
      label: "Reps per session", kind: "bar",
      value: function (s) { return s.reps; },
      rows: function (s) { return [[H.fmtNumber(s.reps), "reps"], [s.sets + " sets", ""]]; }
    });
    drawChart(document.getElementById("chart-time"), sessions, {
      label: "Time per session", kind: "bar", tick: H.fmtClock, steps: [15, 30, 60, 120, 300, 600, 900, 1800, 3600],
      value: function (s) { return s.seconds || 0; },
      rows: function (s) { return [[H.fmtClock(s.seconds), "time"], [s.sets + " sets", ""]]; }
    });
    renderSessions(sessions);
  }

  els.range.addEventListener("click", function (event) {
    var button = event.target.closest("button[data-range]");
    if (!button) return;
    range = button.getAttribute("data-range");
    els.range.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", String(b === button)); });
    renderAll();
  });

  var resizeTimer = null;
  window.addEventListener("resize", function () {
    if (!allSessions.length) return;
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(renderAll, 150);
  });

  H.load(userId, false, dataVersion).then(function (data) {
    var movement = data.movements.find(function (m) { return m.id === movementId; });
    if (movement && !els.name.textContent.trim()) {
      els.name.textContent = movement.name;
      document.title = movement.name + " · Tonal Planner (unofficial)";
    }
    if (!movement || !movement.sessions.length) { els.never.hidden = false; return; }
    allSessions = H.sessionsOf(movement, data.sessionColumns);
    if (window.TonalWebWeightGrid && window.TonalWebWeightGrid.show) window.TonalWebWeightGrid.show(allSessions);
    els.history.hidden = false;
    timed = !!movement.timed;
    // Charts that could only ever be empty: weight, volume and 1RM off the machine; volume, 1RM and reps when timed.
    var hide = { "chart-1rm": movement.noWeight || timed, "chart-volume": movement.noWeight || timed,
      "chart-weight": movement.noWeight, "chart-reps": timed, "chart-time": !timed };
    Object.keys(hide).forEach(function (id) { document.getElementById(id).closest("figure").hidden = !!hide[id]; });
    els.sessionsTable.querySelectorAll(".col-counted").forEach(function (th) { th.hidden = timed; });
    els.sessionsTable.querySelectorAll(".col-timed").forEach(function (th) { th.hidden = !timed; });
    if (timed) document.getElementById("perset-label").textContent = "Each set: time" + (movement.noWeight ? "" : " @ lbs");
    renderAll();
  }).catch(function (error) {
    els.error.textContent = error.message;
    els.error.hidden = false;
  }).finally(function () {
    els.loading.hidden = true;
  });
})();

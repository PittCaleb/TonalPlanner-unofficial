// One program: how far you got, every session in order, your volume through it, and how your
// estimated 1RMs moved from the first time to the last time you did each movement in it.
(function () {
  "use strict";

  var H = window.TonalWebHistory;
  var app = document.getElementById("program-app");
  var source = document.getElementById("program-data");
  if (!app || !H || !source) return;

  var program = JSON.parse(source.textContent);
  var SVG = "http://www.w3.org/2000/svg";
  var els = {
    loading: document.getElementById("history-loading"),
    error: document.getElementById("history-error"),
    none: document.getElementById("program-none"),
    body: document.getElementById("program-body"),
    kpis: document.getElementById("program-kpis"),
    next: document.getElementById("next-up"),
    grid: document.getElementById("session-grid"),
    sessions: document.querySelector("#sessions-table tbody"),
    chart: document.getElementById("volume-chart"),
    chartNote: document.getElementById("chart-note"),
    gains: document.querySelector("#gains-table tbody"),
    gainsNote: document.getElementById("gains-note"),
    tooltip: document.getElementById("chart-tooltip")
  };

  function make(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function svgEl(tag, attrs, parent) {
    var node = document.createElementNS(SVG, tag);
    Object.keys(attrs).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(node);
    return node;
  }

  function cell(tr, content, className) {
    var td = document.createElement("td");
    if (content instanceof Node) td.appendChild(content); else td.textContent = content;
    if (className) td.className = className;
    tr.appendChild(td);
    return td;
  }

  function kpi(label, value, note) {
    var card = make("div", "kpi");
    card.appendChild(make("span", "", label));
    card.appendChild(make("b", "", value));
    if (note) card.appendChild(make("small", "", note));
    return card;
  }

  function workoutLink(w, text) {
    var a = make("a", "", text);
    a.href = "/workouts/" + encodeURIComponent(w.id);
    return a;
  }

  // A session's own page in the library: its blocks, movements and suggested weights (Plan Workout).
  function planLink(s, text) {
    if (!s.workoutId) return text;
    var a = make("a", "", text);
    a.href = "/library/" + encodeURIComponent(s.workoutId) + "?from=program";
    return a;
  }

  function sessionName(s) { return "Week " + (s.week || "?") + ", day " + (s.day || "?"); }

  // Tonal titles program sessions with codes like "WO6 (W2D3)"; the history already reads them as weeks and days.
  function sessionTitle(s, runs) {
    if (runs && runs[0] && runs[0].name) return runs[0].name;
    var match = /^W[O0]?\d+\s*\(\s*W(\d+)\s*D(\d+)\s*\)$/i.exec(s.title || "");
    return match ? "Week " + Number(match[1]) + " - Day " + Number(match[2]) : (s.title || "—");
  }

  function prBadge(count) {
    return count ? make("span", "delta delta-pr", count + (count === 1 ? " PR" : " PRs")) : "—";
  }

  // ---- Totals and what's next ----

  function renderKpis(workouts, done) {
    var sessions = program.sessions || [];
    var doneCount = sessions.filter(function (s) { return done[s.workoutId]; }).length;
    var seconds = 0, volume = 0, prs = 0;
    workouts.forEach(function (w) { seconds += w.duration || 0; volume += w.volume || 0; prs += w.prs.length; });
    var first = workouts[workouts.length - 1].date, last = workouts[0].date;
    els.kpis.replaceChildren(
      kpi("Sessions done", sessions.length ? doneCount + " of " + sessions.length : H.fmtNumber(workouts.length),
        sessions.length ? Math.round((doneCount / sessions.length) * 100) + "% of the program" : ""),
      kpi("Workouts", H.fmtNumber(workouts.length), workouts.length > doneCount && sessions.length ? (workouts.length - doneCount) + (workouts.length - doneCount === 1 ? " repeat" : " repeats") : ""),
      kpi("Time trained", H.fmtDuration(seconds), "avg " + H.fmtDuration(seconds / workouts.length)),
      kpi("Volume (lbs)", H.fmtNumber(volume), "avg " + H.fmtNumber(volume / workouts.length) + " per workout"),
      kpi("1RM PRs", H.fmtNumber(prs), ""),
      kpi("Dates", H.fmtDate(first), first === last ? "" : "to " + H.fmtDate(last))
    );

    els.next.replaceChildren();
    if (!sessions.length) { els.next.hidden = true; return; }
    var next = sessions.find(function (s) { return !done[s.workoutId]; });
    if (next) {
      els.next.appendChild(make("span", "section-kicker", "Next up"));
      var nextName = make("b");
      nextName.append(planLink(next, sessionName(next)));
      els.next.appendChild(nextName);
      els.next.appendChild(make("span", "muted", " · " + (sessions.length - doneCount) + " session" +
        (sessions.length - doneCount === 1 ? "" : "s") + " left"));
    } else {
      // The day the last unfinished session was first done.
      var finishedOn = sessions.map(function (s) {
        return done[s.workoutId].map(function (w) { return w.date; }).sort()[0];
      }).sort().pop();
      els.next.classList.add("is-done");
      els.next.appendChild(make("span", "section-kicker", "Finished"));
      els.next.appendChild(make("b", "", H.fmtDate(finishedOn, true)));
      els.next.appendChild(make("span", "muted", " · every session done"));
    }
  }

  // ---- Every session: a grid at a glance, and a table with the details ----

  function renderSessions(done) {
    var sessions = program.sessions || [];
    var weeks = {};
    sessions.forEach(function (s) { (weeks[s.week || 0] = weeks[s.week || 0] || []).push(s); });
    els.grid.replaceChildren();
    Object.keys(weeks).sort(function (a, b) { return a - b; }).forEach(function (week) {
      var row = make("div", "session-week");
      row.appendChild(make("span", "session-label", "Week " + week));
      weeks[week].forEach(function (s) {
        var runs = done[s.workoutId];
        var box;
        if (runs) {
          box = make("a", "session is-done", runs.length > 1 ? runs.length + "×" : "");
          box.href = "/workouts/" + encodeURIComponent(runs[0].id);
          box.title = sessionName(s) + ": done " + runs.map(function (r) { return H.fmtDate(r.date); }).join(", ");
        } else if (s.workoutId) {
          box = make("a", "session");
          box.href = "/library/" + encodeURIComponent(s.workoutId) + "?from=program";
          box.title = sessionName(s) + ": not done · open its plan";
        } else {
          box = make("span", "session");
          box.title = sessionName(s) + ": not done";
        }
        box.setAttribute("role", "listitem");
        box.setAttribute("aria-label", box.title);
        row.appendChild(box);
      });
      els.grid.appendChild(row);
    });

    // Most programs title sessions by week and day, which the Session column already says.
    var titled = sessions.some(function (s) {
      return !/^Week \d+ - Day \d+$/.test(sessionTitle(s, done[s.workoutId]));
    });
    document.getElementById("workout-col").hidden = !titled;
    els.sessions.replaceChildren();
    sessions.forEach(function (s) {
      var runs = done[s.workoutId] || [];
      var tr = make("tr", runs.length ? "" : "row-muted");
      // The name opens the session's plan in the library; the dates under Done open your own workouts.
      cell(tr, planLink(s, sessionName(s)));
      if (titled) cell(tr, planLink(s, sessionTitle(s, runs)));
      var dates = make("span", "date-list");
      if (!runs.length) dates.textContent = "Not done";
      runs.slice().reverse().forEach(function (w, i) {
        if (i) dates.appendChild(document.createTextNode(", "));
        dates.appendChild(workoutLink(w, H.fmtDate(w.date)));
      });
      cell(tr, dates);
      var best = runs.reduce(function (m, w) { return Math.max(m, w.volume || 0); }, 0);
      cell(tr, runs.length ? H.fmtNumber(best) + (runs.length > 1 ? " best" : "") : "—", "col-num");
      cell(tr, runs.length ? H.fmtDuration(runs[0].duration) : "—", "col-num");
      cell(tr, prBadge(runs.reduce(function (n, w) { return n + w.prs.length; }, 0)), "col-num");
      els.sessions.appendChild(tr);
    });
  }

  // ---- Volume per workout, in the order you did them; bars start at zero ----

  function niceStep(max) {
    var raw = max / 4;
    var magnitude = Math.pow(10, Math.floor(Math.log10(raw || 1)));
    return [1, 2, 2.5, 5, 10].map(function (m) { return m * magnitude; }).find(function (s) { return s >= raw; });
  }

  function shortNumber(v) {
    return v >= 1000 ? (v / 1000).toFixed(v >= 10000 ? 0 : 1).replace(/\.0$/, "") + "k" : String(v);
  }

  function drawVolume(workouts) {
    var list = workouts.slice().reverse();
    var container = els.chart;
    container.replaceChildren();
    var width = Math.max(container.clientWidth, 320), height = 220;
    var pad = { top: 12, right: 12, bottom: 26, left: 44 };
    var innerW = width - pad.left - pad.right, innerH = height - pad.top - pad.bottom;
    var max = Math.max.apply(null, list.map(function (w) { return w.volume || 0; }).concat([1]));
    var step = niceStep(max);
    var top = Math.ceil(max / step) * step;
    function y(v) { return pad.top + innerH - (v / top) * innerH; }
    var slot = innerW / list.length;
    var barW = Math.max(2, Math.min(28, slot - 2));
    var avg = list.reduce(function (n, w) { return n + (w.volume || 0); }, 0) / list.length;
    els.chartNote.textContent = list.length + " workouts · average " + H.fmtNumber(avg) + " lbs";

    var svg = svgEl("svg", { viewBox: "0 0 " + width + " " + height, width: width, height: height, class: "chart-svg",
      role: "img", tabindex: "0", "aria-label": "Volume per workout in " + program.name + ", " + list.length + " workouts" }, container);
    var band = svgEl("rect", { class: "chart-band", y: pad.top, height: innerH, width: slot, visibility: "hidden" }, svg);
    var grid = svgEl("g", { class: "chart-grid-lines" }, svg);
    for (var t = 0; t <= top + step / 2; t += step) {
      svgEl("line", { x1: pad.left, x2: width - pad.right, y1: y(t), y2: y(t) }, grid);
      svgEl("text", { x: pad.left - 8, y: y(t) + 4, "text-anchor": "end", class: "chart-axis" }, svg).textContent = shortNumber(t);
    }
    var every = Math.max(1, Math.ceil(80 / slot));
    list.forEach(function (w, i) {
      var cx = pad.left + slot * (i + 0.5);
      if (i % every === 0) {
        svgEl("text", { x: cx, y: height - 8, "text-anchor": "middle", class: "chart-axis" }, svg)
          .textContent = new Date(w.date + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });
      }
      var v = w.volume || 0;
      if (!v) return;
      var h = Math.max(1, y(0) - y(v));
      var r = Math.min(4, barW / 2, h);
      var x0 = cx - barW / 2, x1 = cx + barW / 2, yTop = y(0) - h;
      svgEl("path", { class: "chart-bar", d: "M" + x0 + "," + y(0) + "V" + (yTop + r) + "Q" + x0 + "," + yTop + " " + (x0 + r) + "," + yTop +
        "H" + (x1 - r) + "Q" + x1 + "," + yTop + " " + x1 + "," + (yTop + r) + "V" + y(0) + "Z" }, svg);
    });
    svgEl("line", { class: "chart-ref", x1: pad.left, x2: width - pad.right, y1: y(avg), y2: y(avg) }, svg);
    var hit = svgEl("rect", { x: pad.left, y: pad.top, width: innerW, height: innerH, class: "chart-hit" }, svg);
    var current = -1;

    function show(i) {
      current = i;
      var w = list[i];
      band.setAttribute("x", pad.left + slot * i);
      band.setAttribute("visibility", "visible");
      var tip = els.tooltip;
      tip.replaceChildren(make("div", "tip-date", H.fmtDate(w.date, true)));
      [[w.name || "Workout", ""], [H.fmtNumber(w.volume), "lbs volume"], [H.fmtDuration(w.duration), "time"]].forEach(function (r) {
        var line = make("div", "tip-row");
        line.appendChild(make("b", "", r[0]));
        if (r[1]) line.appendChild(make("span", "", r[1]));
        tip.appendChild(line);
      });
      if (w.prs.length) {
        var pr = make("div", "tip-row");
        pr.appendChild(make("b", "", String(w.prs.length)));
        pr.appendChild(make("span", "", w.prs.length === 1 ? "1RM PR" : "1RM PRs"));
        tip.appendChild(pr);
      }
      tip.hidden = false;
      var box = svg.getBoundingClientRect();
      var scale = box.width / width;
      var left = box.left + window.scrollX + (pad.left + slot * (i + 1)) * scale + 10;
      if (left + tip.offsetWidth > window.scrollX + document.documentElement.clientWidth - 8) left -= tip.offsetWidth + slot * scale + 20;
      tip.style.left = left + "px";
      tip.style.top = (box.top + window.scrollY + pad.top * scale) + "px";
    }
    function hide() { current = -1; band.setAttribute("visibility", "hidden"); els.tooltip.hidden = true; }
    function at(clientX) {
      var box = svg.getBoundingClientRect();
      var px = (clientX - box.left) * (width / box.width) - pad.left;
      return Math.max(0, Math.min(list.length - 1, Math.floor(px / slot)));
    }
    hit.addEventListener("mousemove", function (e) { show(at(e.clientX)); });
    hit.addEventListener("mouseleave", hide);
    hit.addEventListener("click", function (e) { window.location.href = "/workouts/" + encodeURIComponent(list[at(e.clientX)].id); });
    svg.addEventListener("blur", hide);
    svg.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && current >= 0) { window.location.href = "/workouts/" + encodeURIComponent(list[current].id); return; }
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      var next = current < 0 ? list.length - 1 : current + (e.key === "ArrowRight" ? 1 : -1);
      show(Math.max(0, Math.min(list.length - 1, next)));
    });
  }

  // ---- First vs last estimated 1RM for each movement done at least twice in the program ----

  var gains = { rows: [], sort: { key: "count", dir: "desc" } };

  function renderGains(data, workouts) {
    var inProgram = {};
    workouts.forEach(function (w) { inProgram[w.id] = true; });
    var rows = [];
    data.movements.forEach(function (m) {
      var sessions = H.sessionsOf(m, data.sessionColumns).filter(function (s) {
        return inProgram[s.activityId] && s.best1rm;
      });
      if (sessions.length < 2) return;
      sessions.sort(function (a, b) { return (a.date + a.time).localeCompare(b.date + b.time); });
      var first = sessions[0].best1rm, last = sessions[sessions.length - 1].best1rm;
      rows.push({
        movement: m, name: m.name, count: sessions.length, first: first, last: last,
        best: Math.max.apply(null, sessions.map(function (s) { return s.best1rm; })),
        change: last - first, pct: first ? (last - first) / first : 0
      });
    });
    gains.rows = rows;
    if (!rows.length) {
      els.gainsNote.textContent = "No movement came up at least twice in this program, so there's nothing to compare yet.";
      document.getElementById("gains-table").hidden = true;
      return;
    }
    drawGains();
  }

  function signed(value, text) {
    var sign = value > 0 ? "+" : value < 0 ? "−" : "±";
    return make("span", value > 0 ? "delta-up" : value < 0 ? "delta-down" : "muted", sign + text);
  }

  function drawGains() {
    var sort = gains.sort;
    var rows = gains.rows.slice().sort(function (a, b) {
      var x = a[sort.key], y = b[sort.key];
      var result = typeof x === "string" ? x.localeCompare(y) : x - y;
      if (result === 0) result = b.count - a.count || a.name.localeCompare(b.name);
      else if (sort.dir === "desc") result = -result;
      return result;
    });
    els.gains.replaceChildren();
    rows.forEach(function (r) {
      var tr = make("tr");
      var a = make("a", "", r.name);
      a.href = "/movements/" + encodeURIComponent(r.movement.id);
      if (r.movement.unlisted) a.setAttribute("data-no-add", "");
      cell(tr, a);
      cell(tr, H.fmtNumber(r.count), "col-num");
      cell(tr, H.fmtNumber(r.first, 1), "col-num");
      cell(tr, H.fmtNumber(r.last, 1), "col-num");
      cell(tr, signed(r.change, Math.abs(r.change).toFixed(1)), "col-num");
      cell(tr, signed(r.pct, (Math.abs(r.pct) * 100).toFixed(1) + "%"), "col-num");
      cell(tr, H.fmtNumber(r.best, 1), "col-num");
      els.gains.appendChild(tr);
    });
    document.querySelectorAll("#gains-table th[data-sort]").forEach(function (th) {
      var key = th.getAttribute("data-sort");
      th.setAttribute("aria-sort", key === sort.key ? (sort.dir === "asc" ? "ascending" : "descending") : "none");
    });
  }

  document.querySelectorAll("#gains-table th[data-sort]").forEach(function (th) {
    var button = make("button", "sort-button");
    button.type = "button";
    while (th.firstChild) button.appendChild(th.firstChild);
    th.appendChild(button);
    button.addEventListener("click", function () {
      var key = th.getAttribute("data-sort");
      if (gains.sort.key === key) gains.sort.dir = gains.sort.dir === "asc" ? "desc" : "asc";
      else gains.sort = { key: key, dir: key === "name" ? "asc" : "desc" };
      drawGains();
    });
  });

  H.load(app.getAttribute("data-user"), false, app.getAttribute("data-version")).then(function (data) {
    var workouts = data.workouts.filter(function (w) { return w.programId === program.id; });
    if (!workouts.length) { els.none.hidden = false; return; }
    var done = H.sessionsDone(program, workouts);
    els.body.hidden = false;
    renderKpis(workouts, done);
    renderSessions(done);
    drawVolume(workouts);
    renderGains(data, workouts);
    var resize = null;
    window.addEventListener("resize", function () { clearTimeout(resize); resize = setTimeout(function () { drawVolume(workouts); }, 150); });
  }).catch(function (error) {
    els.error.textContent = error.message;
    els.error.hidden = false;
  }).finally(function () {
    els.loading.hidden = true;
  });
})();

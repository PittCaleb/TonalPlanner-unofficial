// One coach: your totals with them, workouts by month, how far you got through each of their
// programs, the single workouts you keep coming back to, and every workout you did with them.
(function () {
  "use strict";

  var H = window.TonalWebHistory;
  var app = document.getElementById("coach-app");
  if (!app || !H || !document.getElementById("coach-body")) return;

  var coachId = app.getAttribute("data-coach");
  var coachName = app.getAttribute("data-name");
  var SVG = "http://www.w3.org/2000/svg";
  var els = {
    loading: document.getElementById("history-loading"),
    error: document.getElementById("history-error"),
    none: document.getElementById("coach-none"),
    body: document.getElementById("coach-body"),
    kpis: document.getElementById("coach-kpis"),
    chart: document.getElementById("month-chart"),
    chartNote: document.getElementById("chart-note"),
    programs: document.getElementById("program-cards"),
    programsNote: document.getElementById("programs-note"),
    singles: document.getElementById("singles"),
    singleRows: document.querySelector("#singles-table tbody"),
    rows: document.querySelector("#coach-workouts tbody"),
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

  function daysAgo(iso) {
    var parts = iso.split("-");
    var then = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    var days = Math.round((new Date().setHours(0, 0, 0, 0) - then) / 86400000);
    if (days <= 0) return "today";
    if (days === 1) return "yesterday";
    if (days < 60) return days + " days ago";
    if (days < 730) return Math.round(days / 30.4) + " months ago";
    return (days / 365.25).toFixed(1) + " years ago";
  }

  // ---- Totals ----

  function renderKpis(workouts, coachedTotal) {
    var seconds = 0, volume = 0, prs = 0;
    workouts.forEach(function (w) { seconds += w.duration || 0; volume += w.volume || 0; prs += w.prs.length; });
    var first = workouts[workouts.length - 1], last = workouts[0];
    els.kpis.replaceChildren(
      kpi("Workouts", H.fmtNumber(workouts.length),
        coachedTotal ? Math.round((workouts.length / coachedTotal) * 100) + "% of your coached workouts" : ""),
      kpi("Time trained", H.fmtDuration(seconds), "avg " + H.fmtDuration(seconds / workouts.length)),
      kpi("Volume (lbs)", H.fmtNumber(volume), "avg " + H.fmtNumber(volume / workouts.length)),
      kpi("1RM PRs", H.fmtNumber(prs), ""),
      kpi("First workout", H.fmtDate(first.date), daysAgo(first.date)),
      kpi("Last workout", H.fmtDate(last.date), daysAgo(last.date))
    );
  }

  // ---- Workouts by month: one bar per month from the first to now, bars from zero ----

  function monthKey(iso) { return iso.slice(0, 7); }

  function monthsBetween(firstKey, lastKey) {
    var out = [];
    var y = Number(firstKey.slice(0, 4)), m = Number(firstKey.slice(5, 7));
    var endY = Number(lastKey.slice(0, 4)), endM = Number(lastKey.slice(5, 7));
    while (y < endY || (y === endY && m <= endM)) {
      out.push(y + "-" + String(m).padStart(2, "0"));
      m += 1;
      if (m > 12) { m = 1; y += 1; }
    }
    return out;
  }

  function monthLabel(key, long) {
    var date = new Date(Number(key.slice(0, 4)), Number(key.slice(5, 7)) - 1, 1);
    return date.toLocaleDateString(undefined, long ? { month: "long", year: "numeric" } : { month: "short", year: "2-digit" });
  }

  function drawMonths(workouts) {
    var counts = {}, volumes = {};
    workouts.forEach(function (w) {
      var k = monthKey(w.date);
      counts[k] = (counts[k] || 0) + 1;
      volumes[k] = (volumes[k] || 0) + (w.volume || 0);
    });
    var now = new Date();
    var thisMonth = now.getFullYear() + "-" + String(now.getMonth() + 1).padStart(2, "0");
    var months = monthsBetween(monthKey(workouts[workouts.length - 1].date), thisMonth);
    var active = months.filter(function (k) { return counts[k]; }).length;
    els.chartNote.textContent = active + " of " + months.length + " months with a workout";

    var container = els.chart;
    container.replaceChildren();
    var width = Math.max(container.clientWidth, 320), height = 200;
    var pad = { top: 12, right: 12, bottom: 26, left: 34 };
    var innerW = width - pad.left - pad.right, innerH = height - pad.top - pad.bottom;
    var max = Math.max.apply(null, months.map(function (k) { return counts[k] || 0; }));
    var step = max <= 5 ? 1 : max <= 10 ? 2 : max <= 25 ? 5 : 10;
    var top = Math.ceil(max / step) * step || 1;
    function y(v) { return pad.top + innerH - (v / top) * innerH; }
    var slot = innerW / months.length;
    var barW = Math.max(2, Math.min(28, slot - 2));

    var svg = svgEl("svg", { viewBox: "0 0 " + width + " " + height, width: width, height: height, class: "chart-svg",
      role: "img", tabindex: "0", "aria-label": "Workouts with " + coachName + " per month, " + months.length + " months" }, container);
    var grid = svgEl("g", { class: "chart-grid-lines" }, svg);
    for (var t = 0; t <= top; t += step) {
      svgEl("line", { x1: pad.left, x2: width - pad.right, y1: y(t), y2: y(t) }, grid);
      svgEl("text", { x: pad.left - 8, y: y(t) + 4, "text-anchor": "end", class: "chart-axis" }, svg).textContent = String(t);
    }
    // Short ranges label every few months; long ones label each January (every few years if crowded).
    var every = Math.max(1, Math.ceil(70 / slot));
    var yearEvery = Math.max(1, Math.ceil(50 / (slot * 12)));
    months.forEach(function (k, i) {
      var cx = pad.left + slot * (i + 0.5);
      var label = null;
      if (months.length <= 14) {
        if (i % every === 0) label = monthLabel(k);
      } else if (k.slice(5) === "01" && Number(k.slice(0, 4)) % yearEvery === 0) {
        label = k.slice(0, 4);
      }
      if (label) svgEl("text", { x: cx, y: height - 8, "text-anchor": "middle", class: "chart-axis" }, svg).textContent = label;
      var c = counts[k] || 0;
      if (!c) return;
      var h = Math.max(1, y(0) - y(c));
      var r = Math.min(4, barW / 2, h);
      var x0 = cx - barW / 2, x1 = cx + barW / 2, yTop = y(0) - h;
      svgEl("path", { class: "chart-bar", d: "M" + x0 + "," + y(0) + "V" + (yTop + r) + "Q" + x0 + "," + yTop + " " + (x0 + r) + "," + yTop +
        "H" + (x1 - r) + "Q" + x1 + "," + yTop + " " + x1 + "," + (yTop + r) + "V" + y(0) + "Z" }, svg);
    });

    var highlight = svgEl("rect", { class: "chart-band", y: pad.top, height: innerH, width: slot, visibility: "hidden" }, svg);
    var hit = svgEl("rect", { x: pad.left, y: pad.top, width: innerW, height: innerH, class: "chart-hit" }, svg);
    svg.insertBefore(highlight, svg.firstChild.nextSibling);
    var current = -1;

    function show(i) {
      current = i;
      var k = months[i];
      highlight.setAttribute("x", pad.left + slot * i);
      highlight.setAttribute("visibility", "visible");
      var tip = els.tooltip;
      tip.replaceChildren(make("div", "tip-date", monthLabel(k, true)));
      [[H.fmtNumber(counts[k] || 0), (counts[k] === 1 ? "workout" : "workouts")],
       [H.fmtNumber(volumes[k] || 0), "lbs volume"]].forEach(function (r) {
        var line = make("div", "tip-row");
        line.appendChild(make("b", "", r[0]));
        line.appendChild(make("span", "", r[1]));
        tip.appendChild(line);
      });
      tip.hidden = false;
      var box = svg.getBoundingClientRect();
      var scale = box.width / width;
      var left = box.left + window.scrollX + (pad.left + slot * (i + 1)) * scale + 10;
      if (left + tip.offsetWidth > window.scrollX + document.documentElement.clientWidth - 8) left -= tip.offsetWidth + slot * scale + 20;
      tip.style.left = left + "px";
      tip.style.top = (box.top + window.scrollY + pad.top * scale) + "px";
    }
    function hide() { current = -1; highlight.setAttribute("visibility", "hidden"); els.tooltip.hidden = true; }
    function at(clientX) {
      var box = svg.getBoundingClientRect();
      var px = (clientX - box.left) * (width / box.width) - pad.left;
      return Math.max(0, Math.min(months.length - 1, Math.floor(px / slot)));
    }
    hit.addEventListener("mousemove", function (e) { show(at(e.clientX)); });
    hit.addEventListener("mouseleave", hide);
    svg.addEventListener("blur", hide);
    svg.addEventListener("keydown", function (e) {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      var next = current < 0 ? months.length - 1 : current + (e.key === "ArrowRight" ? 1 : -1);
      show(Math.max(0, Math.min(months.length - 1, next)));
    });
  }

  // ---- Programs: a card each, with a week-by-day grid of sessions ----

  function programCard(program, done) {
    // done: workout id -> [workouts], newest first
    var sessions = program.sessions || [];
    var doneCount = sessions.filter(function (s) { return done[s.workoutId]; }).length;
    var allRuns = [];
    Object.keys(done).forEach(function (id) { allRuns = allRuns.concat(done[id]); });
    allRuns.sort(function (a, b) { return a.date.localeCompare(b.date); });
    var finished = sessions.length && doneCount === sessions.length;

    var card = make("article", "program-card");
    var head = make("div", "program-head");
    var title = make("h3", "program-name");
    var link = make("a", "", program.name);
    link.href = "/workouts?program=" + encodeURIComponent(program.name);
    link.title = "Every workout you did in " + program.name;
    title.appendChild(link);
    head.appendChild(title);
    var status = make("span", "program-status " + (finished ? "is-done" : "is-open"),
      finished ? "Finished" : sessions.length ? doneCount + " of " + sessions.length : "In progress");
    head.appendChild(status);
    card.appendChild(head);

    var meta = [];
    if (program.level) meta.push(program.level.charAt(0) + program.level.slice(1).toLowerCase());
    if (program.weeks) meta.push(program.weeks + " week" + (program.weeks === 1 ? "" : "s"));
    if (program.workoutsPerWeek) meta.push(program.workoutsPerWeek + " a week");
    if (allRuns.length) meta.push(H.fmtDate(allRuns[0].date) + (allRuns.length > 1 ? " – " + H.fmtDate(allRuns[allRuns.length - 1].date) : ""));
    card.appendChild(make("p", "program-meta", meta.join(" · ")));

    if (sessions.length) {
      var weeks = {};
      sessions.forEach(function (s) { (weeks[s.week || 0] = weeks[s.week || 0] || []).push(s); });
      var grid = make("div", "session-grid");
      grid.setAttribute("role", "list");
      Object.keys(weeks).sort(function (a, b) { return a - b; }).forEach(function (week) {
        var row = make("div", "session-week");
        row.appendChild(make("span", "session-label", "Week " + week));
        weeks[week].sort(function (a, b) { return (a.day || 0) - (b.day || 0); }).forEach(function (s) {
          var runs = done[s.workoutId];
          var name = "Week " + (s.week || "?") + ", day " + (s.day || "?");
          var box;
          if (runs) {
            box = make("a", "session is-done");
            box.href = "/workouts/" + encodeURIComponent(runs[0].id);
            box.title = name + ": done " + runs.map(function (r) { return H.fmtDate(r.date); }).join(", ");
            if (runs.length > 1) box.textContent = runs.length + "×";
          } else {
            box = make("span", "session");
            box.title = name + ": not done";
          }
          box.setAttribute("role", "listitem");
          box.setAttribute("aria-label", box.title);
          row.appendChild(box);
        });
        grid.appendChild(row);
      });
      card.appendChild(grid);
    } else {
      card.appendChild(make("p", "muted", allRuns.length + " workout" + (allRuns.length === 1 ? "" : "s") + " done."));
    }

    if (program.description) {
      var more = make("details", "program-about");
      more.appendChild(make("summary", "", "About this program"));
      more.appendChild(make("p", "", program.description));
      card.appendChild(more);
    }
    return { card: card, last: allRuns.length ? allRuns[allRuns.length - 1].date : "" };
  }

  function renderPrograms(workouts) {
    var byProgram = {};
    workouts.forEach(function (w) {
      if (!w.programId) return;
      (byProgram[w.programId] = byProgram[w.programId] || []).push(w);
    });
    var ids = Object.keys(byProgram);
    if (!ids.length) {
      els.programsNote.textContent = "You haven't done any of " + coachName + "'s programs yet.";
      return Promise.resolve();
    }
    return H.getJson("/api/programs?ids=" + encodeURIComponent(ids.join(","))).then(function (result) {
      var programs = result.programs || {};
      var cards = ids.map(function (id) {
        var program = programs[id] || { name: byProgram[id][0].program || "Program", sessions: [] };
        var sessionIds = {};
        (program.sessions || []).forEach(function (s) { sessionIds[s.workoutId] = true; });
        var done = {};
        byProgram[id].forEach(function (w) {
          // Match on the workout itself; fall back to its week and day when the program has been reissued.
          var key = w.workoutId;
          if (!sessionIds[key]) {
            var match = (program.sessions || []).find(function (s) { return s.week === w.week && s.day === w.day; });
            if (match) key = match.workoutId;
          }
          (done[key] = done[key] || []).push(w);
        });
        return programCard(program, done);
      });
      cards.sort(function (a, b) { return b.last.localeCompare(a.last); });
      els.programs.replaceChildren.apply(els.programs, cards.map(function (c) { return c.card; }));
    }).catch(function () {
      els.programsNote.textContent = "We couldn't load " + coachName + "'s programs from Tonal just now.";
    });
  }

  // ---- Single workouts, grouped by name ----

  function renderSingles(workouts) {
    var groups = {};
    workouts.forEach(function (w) {
      if (w.programId) return;
      var key = w.workoutId || w.name;
      var g = groups[key] = groups[key] || { name: w.name || "Workout", runs: [] };
      g.runs.push(w);
    });
    var list = Object.keys(groups).map(function (k) { return groups[k]; });
    if (!list.length) return;
    list.sort(function (a, b) { return b.runs.length - a.runs.length || b.runs[0].date.localeCompare(a.runs[0].date); });
    els.singleRows.replaceChildren();
    list.forEach(function (g) {
      var tr = make("tr");
      var volumes = g.runs.map(function (w) { return w.volume || 0; });
      var total = volumes.reduce(function (a, b) { return a + b; }, 0);
      cell(tr, workoutLink(g.runs[0], g.name));
      cell(tr, H.fmtNumber(g.runs.length), "col-num");
      cell(tr, H.fmtNumber(total / g.runs.length), "col-num");
      cell(tr, H.fmtNumber(Math.max.apply(null, volumes)), "col-num");
      cell(tr, H.fmtDate(g.runs[0].date), "col-num col-date");
      els.singleRows.appendChild(tr);
    });
    els.singles.hidden = false;
  }

  // ---- Every workout ----

  function renderWorkouts(workouts) {
    els.rows.replaceChildren();
    workouts.forEach(function (w) {
      var tr = make("tr", "row-link");
      tr.setAttribute("data-href", "/workouts/" + encodeURIComponent(w.id));
      cell(tr, H.fmtDate(w.date) + (w.time ? " · " + w.time : ""));
      cell(tr, w.program || "—", w.program ? "" : "muted");
      cell(tr, workoutLink(w, w.name || "Workout"));
      cell(tr, H.fmtDuration(w.duration), "col-num");
      cell(tr, H.fmtNumber(w.movements.length), "col-num");
      cell(tr, H.fmtNumber(w.volume), "col-num");
      var prs = "—";
      if (w.prs.length) { prs = make("span", "delta delta-pr", w.prs.length + (w.prs.length === 1 ? " PR" : " PRs")); }
      cell(tr, prs, "col-num");
      els.rows.appendChild(tr);
    });
  }

  document.querySelector("#coach-workouts tbody").addEventListener("click", function (event) {
    if (event.target.closest("a")) return;
    var tr = event.target.closest("tr[data-href]");
    if (tr) window.location.href = tr.getAttribute("data-href");
  });

  H.load(app.getAttribute("data-user"), false, app.getAttribute("data-version")).then(function (data) {
    var workouts = data.workouts.filter(function (w) { return w.coachId === coachId; });
    var coachedTotal = data.workouts.filter(function (w) { return w.coachId; }).length;
    if (!workouts.length) {
      els.none.textContent = "You haven't done a workout with " + coachName + " yet.";
      els.none.hidden = false;
      return null;
    }
    els.body.hidden = false;
    renderKpis(workouts, coachedTotal);
    drawMonths(workouts);
    renderSingles(workouts);
    renderWorkouts(workouts);
    var resize = null;
    window.addEventListener("resize", function () { clearTimeout(resize); resize = setTimeout(function () { drawMonths(workouts); }, 150); });
    return renderPrograms(workouts);
  }).catch(function (error) {
    els.error.textContent = error.message;
    els.error.hidden = false;
  }).finally(function () {
    els.loading.hidden = true;
  });
})();

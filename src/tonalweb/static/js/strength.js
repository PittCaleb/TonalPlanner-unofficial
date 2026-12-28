// Strength trends: one small chart per lift of estimated 1RM over time, grouped by body area,
// with where each lift stands against its all-time best and call-outs for the biggest movers
// and the longest plateaus.
(function () {
  "use strict";

  var H = window.TonalWebHistory;
  var app = document.getElementById("strength-app");
  if (!app || !H) return;

  var SVG = "http://www.w3.org/2000/svg";
  var DAY = 86400000;
  var MIN_SESSIONS = 4;
  var RECENT_DAYS = 56;     // 8 weeks: a best inside this is "climbing"; no session inside it is "not recent"
  var BELOW_BEST = 0.9;     // under 90% of the all-time best is "below best"

  var els = {
    summary: document.getElementById("history-summary"),
    loading: document.getElementById("history-loading"),
    error: document.getElementById("history-error"),
    body: document.getElementById("strength-body"),
    kpis: document.getElementById("strength-kpis"),
    callouts: document.getElementById("callouts"),
    groups: document.getElementById("strength-groups"),
    empty: document.getElementById("strength-empty"),
    tooltip: document.getElementById("chart-tooltip"),
    reload: document.getElementById("reload-history"),
    clear: document.getElementById("f-clear")
  };
  var filters = {
    w: document.getElementById("f-window"),
    region: document.getElementById("f-region"),
    status: document.getElementById("f-status"),
    sort: document.getElementById("f-sort")
  };
  var DEFAULTS = { w: "365", region: "", status: "", sort: "count" };
  var STATUS = {
    climbing: { label: "Climbing", note: "A new high for this range in the last 8 weeks" },
    plateau: { label: "Plateau", note: "No new high for this range in 8+ weeks" },
    below: { label: "Below best", note: "More than 10% under this range's high" },
    stale: { label: "Not recent", note: "Not done in 8 weeks" }
  };
  var REGION_ORDER = ["Upper Body", "Lower Body", "Core", "Full Body"];

  var data = null;

  // ---- Helpers ----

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
  function dayNumber(iso) {
    var p = iso.split("-");
    return Math.round(new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2])).getTime() / DAY);
  }
  function todayNumber() { var n = new Date(); return Math.round(new Date(n.getFullYear(), n.getMonth(), n.getDate()).getTime() / DAY); }
  function median(values) {
    var v = values.slice().sort(function (a, b) { return a - b; });
    var mid = Math.floor(v.length / 2);
    return v.length % 2 ? v[mid] : (v[mid - 1] + v[mid]) / 2;
  }
  function weeksText(days) {
    var weeks = Math.floor(days / 7);
    if (weeks < 1) return "this week";
    if (weeks < 52) return weeks + (weeks === 1 ? " week ago" : " weeks ago");
    var months = Math.round(days / 30.4);
    return months < 24 ? months + " months ago" : (days / 365).toFixed(1).replace(/\.0$/, "") + " years ago";
  }
  function pct(value) {
    var sign = value > 0 ? "+" : value < 0 ? "−" : "±";
    return sign + Math.abs(value * 100).toFixed(1) + "%";
  }

  // Tonal sends body areas in capitals ("UPPER BODY"); show them as "Upper Body".
  function regionName(raw) {
    if (!raw) return "Other";
    return String(raw).toLowerCase().replace(/\b[a-z]/g, function (c) { return c.toUpperCase(); });
  }

  // ---- One record per lift for the chosen window ----

  function buildLifts() {
    var start = H.windowStart(filters.w.value);
    var today = todayNumber();
    var lifts = [];
    data.movements.forEach(function (m) {
      if (m.onMachine === false) return;
      // Recovery-mode sessions are light on purpose, so they say nothing about strength.
      var logged = H.sessionsOf(m, data.sessionColumns).filter(function (s) { return s.best1rm > 0 && s.date; });
      var all = logged.filter(function (s) { return !s.recovery; });
      if (!all.length) return;
      all.sort(function (a, b) { return (a.date + (a.time || "")).localeCompare(b.date + (b.time || "")); });
      var bestAll = all.reduce(function (best, s) { return !best || s.best1rm > best.best1rm ? s : best; }, null);
      if (bestAll.best1rm < 10) return; // bodyweight-style moves log a token 1RM
      var sessions = all.filter(function (s) { return !start || s.date >= start; });
      if (sessions.length < MIN_SESSIONS) return;
      var leftOut = logged.filter(function (s) { return s.recovery && (!start || s.date >= start); }).length;

      var head = sessions.slice(0, 3).map(function (s) { return s.best1rm; });
      var tail = sessions.slice(-3).map(function (s) { return s.best1rm; });
      var startValue = median(head), nowValue = median(tail);
      var last = sessions[sessions.length - 1];
      // Status is judged against the best in the range, so a lift you're rebuilding counts as climbing.
      // Ties keep the first time you reached it: matching a high isn't a new one.
      var bestHere = sessions.reduce(function (best, s) { return !best || s.best1rm > best.best1rm ? s : best; }, null);
      var sinceBest = today - dayNumber(bestHere.date);
      var sinceAll = today - dayNumber(bestAll.date);
      var sinceLast = today - dayNumber(last.date);
      var status = sinceLast > RECENT_DAYS ? "stale"
        : sinceBest <= RECENT_DAYS ? "climbing"
        : nowValue < bestHere.best1rm * BELOW_BEST ? "below" : "plateau";

      lifts.push({
        movement: m, name: m.name, region: regionName(m.bodyRegion),
        sessions: sessions, count: sessions.length,
        start: startValue, now: nowValue, gain: startValue ? (nowValue - startValue) / startValue : 0,
        best: bestAll.best1rm, bestDate: bestAll.date, sinceAll: sinceAll,
        bestHere: bestHere.best1rm, bestHereDate: bestHere.date, sinceBest: sinceBest,
        last: last, sinceLast: sinceLast, status: status, leftOut: leftOut
      });
    });
    return lifts;
  }

  function sortLifts(lifts) {
    var key = filters.sort.value;
    return lifts.sort(function (a, b) {
      if (key === "name") return a.name.localeCompare(b.name);
      if (key === "gain") return b.gain - a.gain || b.count - a.count;
      if (key === "stall") return b.sinceBest - a.sinceBest || b.count - a.count;
      return b.count - a.count || a.name.localeCompare(b.name);
    });
  }

  // ---- Totals and call-outs ----

  function kpi(label, value, note, status) {
    var card = make("div", "kpi" + (status ? " kpi-status kpi-" + status : ""));
    card.appendChild(make("span", "", label));
    card.appendChild(make("b", "", value));
    if (note) card.appendChild(make("small", "", note));
    return card;
  }

  function renderKpis(lifts) {
    var counts = { climbing: 0, plateau: 0, below: 0, stale: 0 };
    lifts.forEach(function (l) { counts[l.status]++; });
    var active = lifts.filter(function (l) { return l.status !== "stale"; });
    var avgGain = active.length ? active.reduce(function (n, l) { return n + l.gain; }, 0) / active.length : 0;
    els.kpis.replaceChildren(
      kpi("Lifts tracked", H.fmtNumber(lifts.length), MIN_SESSIONS + "+ sessions in this range"),
      kpi("Average change", active.length ? pct(avgGain) : "—", "start to now, lifts done lately"),
      kpi("Climbing", H.fmtNumber(counts.climbing), STATUS.climbing.note, "climbing"),
      kpi("Plateau", H.fmtNumber(counts.plateau), STATUS.plateau.note, "plateau"),
      kpi("Below best", H.fmtNumber(counts.below), STATUS.below.note, "below"),
      kpi("Not recent", H.fmtNumber(counts.stale), STATUS.stale.note, "stale")
    );
  }

  function callout(title, note, items, describe) {
    var box = make("div", "callout");
    box.appendChild(make("h2", "info-title", title));
    box.appendChild(make("p", "muted callout-note", note));
    var list = make("ol", "callout-list");
    if (!items.length) list.appendChild(make("li", "muted", "Nothing here right now."));
    items.forEach(function (l) {
      var li = make("li");
      var a = make("a", "", l.name);
      a.href = "/movements/" + encodeURIComponent(l.movement.id);
      if (l.movement.unlisted) a.setAttribute("data-no-add", "");
      li.appendChild(a);
      li.appendChild(make("span", "callout-value", describe(l)));
      list.appendChild(li);
    });
    box.appendChild(list);
    return box;
  }

  function renderCallouts(lifts) {
    var active = lifts.filter(function (l) { return l.status !== "stale"; });
    var climbers = active.filter(function (l) { return l.gain > 0; })
      .sort(function (a, b) { return b.gain - a.gain; }).slice(0, 5);
    var stuck = active.filter(function (l) { return l.status === "plateau" || l.status === "below"; })
      .sort(function (a, b) { return b.sinceBest - a.sinceBest; }).slice(0, 5);
    var slipping = active.filter(function (l) { return l.gain < 0; })
      .sort(function (a, b) { return a.gain - b.gain; }).slice(0, 5);
    els.callouts.replaceChildren(
      callout("Climbing fastest", "Biggest gain from start to now, for lifts you've done in the last 8 weeks.", climbers,
        function (l) { return pct(l.gain) + " · " + H.fmtNumber(l.start, 1) + " → " + H.fmtNumber(l.now, 1); }),
      callout("Stuck longest", "Lifts you still do whose high for this range is oldest.", stuck,
        function (l) { return "high " + H.fmtNumber(l.bestHere, 1) + ", " + weeksText(l.sinceBest); }),
      callout("Slipping", "Lifts you still do that are lower now than at the start of the range.", slipping,
        function (l) { return pct(l.gain) + " · " + H.fmtNumber(l.start, 1) + " → " + H.fmtNumber(l.now, 1); })
    );
  }

  // ---- One card per lift ----

  function sparkline(lift) {
    var width = 300, height = 96, pad = { top: 8, right: 6, bottom: 6, left: 6 };
    var sessions = lift.sessions;
    var days = sessions.map(function (s) { return dayNumber(s.date); });
    var first = days[0], lastDay = Math.max(days[days.length - 1], first + 1);
    var values = sessions.map(function (s) { return s.best1rm; }).concat([lift.best]);
    var lo = Math.min.apply(null, values), hi = Math.max.apply(null, values);
    var span = Math.max(hi - lo, hi * 0.05);
    lo = Math.max(0, lo - span * 0.12); hi = hi + span * 0.12;
    function x(d) { return pad.left + ((d - first) / (lastDay - first)) * (width - pad.left - pad.right); }
    function y(v) { return pad.top + (1 - (v - lo) / (hi - lo)) * (height - pad.top - pad.bottom); }

    var svg = svgEl("svg", { viewBox: "0 0 " + width + " " + height, class: "spark", preserveAspectRatio: "none",
      role: "img", tabindex: "0",
      "aria-label": lift.name + " estimated 1RM, " + sessions.length + " sessions, from " + H.fmtNumber(lift.start, 1) +
        " to " + H.fmtNumber(lift.now, 1) + ". All-time best " + H.fmtNumber(lift.best, 1) + "." }, null);
    svgEl("line", { x1: pad.left, x2: width - pad.right, y1: y(lift.best), y2: y(lift.best), class: "spark-best" }, svg);
    var d = sessions.map(function (s, i) { return (i ? "L" : "M") + x(days[i]).toFixed(1) + "," + y(s.best1rm).toFixed(1); }).join("");
    svgEl("path", { d: d, class: "spark-line" }, svg);
    sessions.forEach(function (s, i) {
      if (s.best1rm === lift.best && s.date === lift.bestDate) {
        svgEl("circle", { cx: x(days[i]), cy: y(s.best1rm), r: 4, class: "spark-best-dot" }, svg);
      }
    });
    var lastI = sessions.length - 1;
    svgEl("circle", { cx: x(days[lastI]), cy: y(sessions[lastI].best1rm), r: 3.5, class: "spark-last" }, svg);
    var marker = svgEl("circle", { r: 4, class: "spark-hover", visibility: "hidden" }, svg);

    var current = -1;
    function show(i) {
      current = i;
      var s = sessions[i];
      marker.setAttribute("cx", x(days[i])); marker.setAttribute("cy", y(s.best1rm));
      marker.setAttribute("visibility", "visible");
      var t = els.tooltip;
      t.replaceChildren(make("div", "tip-date", H.fmtDate(s.date, true)));
      var row = make("div", "tip-row");
      row.appendChild(make("b", "", H.fmtNumber(s.best1rm, 1)));
      row.appendChild(make("span", "", "estimated 1RM" + (s.best1rm === lift.best && s.date === lift.bestDate ? " · all-time best" : "")));
      t.appendChild(row);
      t.hidden = false;
      var box = svg.getBoundingClientRect();
      var px = box.left + window.scrollX + (x(days[i]) / width) * box.width;
      var left = px + 12;
      if (left + t.offsetWidth > window.scrollX + document.documentElement.clientWidth - 8) left = px - t.offsetWidth - 12;
      t.style.left = left + "px";
      t.style.top = (box.top + window.scrollY - 8) + "px";
    }
    function hide() { current = -1; marker.setAttribute("visibility", "hidden"); els.tooltip.hidden = true; }
    function nearest(clientX) {
      var box = svg.getBoundingClientRect();
      var target = first + ((clientX - box.left) / box.width * width - pad.left) / (width - pad.left - pad.right) * (lastDay - first);
      var best = 0;
      days.forEach(function (dd, i) { if (Math.abs(dd - target) < Math.abs(days[best] - target)) best = i; });
      return best;
    }
    svg.addEventListener("mousemove", function (e) { var i = nearest(e.clientX); if (i !== current) show(i); });
    svg.addEventListener("mouseleave", hide);
    svg.addEventListener("blur", hide);
    svg.addEventListener("keydown", function (e) {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      var next = current < 0 ? lastI : current + (e.key === "ArrowRight" ? 1 : -1);
      show(Math.max(0, Math.min(lastI, next)));
    });
    return svg;
  }

  function card(lift) {
    var box = make("article", "lift-card lift-" + lift.status);
    var head = make("div", "lift-head");
    var a = make("a", "lift-name", lift.name);
    a.href = "/movements/" + encodeURIComponent(lift.movement.id);
    if (lift.movement.unlisted) a.setAttribute("data-no-add", "");
    head.appendChild(a);
    var chip = make("span", "lift-status", STATUS[lift.status].label);
    chip.title = STATUS[lift.status].note;
    head.appendChild(chip);
    box.appendChild(head);
    box.appendChild(sparkline(lift));

    var stats = make("dl", "lift-stats");
    function stat(label, value, className) {
      var wrap = make("div", className || "");
      wrap.appendChild(make("dt", "", label));
      wrap.appendChild(make("dd", "", value));
      stats.appendChild(wrap);
    }
    stat("Start → now", H.fmtNumber(lift.start, 1) + " → " + H.fmtNumber(lift.now, 1));
    stat("Change", pct(lift.gain), lift.gain > 0.005 ? "is-up" : lift.gain < -0.005 ? "is-down" : "");
    stat("High in range", H.fmtNumber(lift.bestHere, 1) + " · " + weeksText(lift.sinceBest));
    stat("All-time best", lift.bestDate === lift.bestHereDate ? "same" : H.fmtNumber(lift.best, 1) + " · " + weeksText(lift.sinceAll));
    stat("Sessions", H.fmtNumber(lift.count));
    stat("Last done", weeksText(lift.sinceLast));
    if (lift.leftOut) {
      stats.appendChild(make("p", "lift-left-out", lift.leftOut + (lift.leftOut === 1 ? " recovery-mode session" : " recovery-mode sessions") + " left out"));
    }
    box.appendChild(stats);
    return box;
  }

  // ---- Page ----

  function regionRank(name) {
    var i = REGION_ORDER.indexOf(name);
    return i < 0 ? REGION_ORDER.length : i;
  }

  function render() {
    var all = buildLifts();
    var regions = {};
    all.forEach(function (l) { regions[l.region] = true; });
    var pending = filters.region.value;
    while (filters.region.options.length > 1) filters.region.remove(1);
    Object.keys(regions).sort(function (a, b) { return regionRank(a) - regionRank(b) || a.localeCompare(b); }).forEach(function (r) {
      var o = document.createElement("option");
      o.value = o.textContent = r;
      filters.region.appendChild(o);
    });
    filters.region.value = regions[pending] ? pending : "";

    var shown = all.filter(function (l) {
      return (!filters.region.value || l.region === filters.region.value) && (!filters.status.value || l.status === filters.status.value);
    });
    var forTotals = all.filter(function (l) { return !filters.region.value || l.region === filters.region.value; });
    renderKpis(forTotals);
    renderCallouts(forTotals);

    els.groups.replaceChildren();
    var byRegion = {};
    sortLifts(shown).forEach(function (l) { (byRegion[l.region] = byRegion[l.region] || []).push(l); });
    Object.keys(byRegion).sort(function (a, b) { return regionRank(a) - regionRank(b) || a.localeCompare(b); }).forEach(function (region) {
      var section = make("section", "lift-group");
      section.appendChild(make("h2", "dash-sub", region + " · " + byRegion[region].length));
      var grid = make("div", "lift-grid");
      byRegion[region].forEach(function (l) { grid.appendChild(card(l)); });
      section.appendChild(grid);
      els.groups.appendChild(section);
    });
    els.empty.hidden = shown.length > 0;
    var label = filters.w.options[filters.w.selectedIndex].textContent.toLowerCase();
    els.summary.textContent = H.fmtNumber(shown.length) + (shown.length === 1 ? " lift" : " lifts") + " with " + MIN_SESSIONS +
      " or more sessions, " + label + ".";
    writeUrl();
  }

  function readUrl() {
    var params = new URLSearchParams(window.location.search);
    Object.keys(filters).forEach(function (name) {
      var v = params.get(name);
      if (v === null) return;
      if (filters[name].tagName === "SELECT" && name !== "region" &&
          !Array.prototype.some.call(filters[name].options, function (o) { return o.value === v; })) return;
      if (name === "region") filters.region.setAttribute("data-pending", v);
      else filters[name].value = v;
    });
  }

  function writeUrl() {
    var params = new URLSearchParams();
    Object.keys(filters).forEach(function (name) {
      if (filters[name].value && filters[name].value !== DEFAULTS[name]) params.set(name, filters[name].value);
    });
    var query = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (query ? "?" + query : ""));
  }

  Object.keys(filters).forEach(function (name) { filters[name].addEventListener("change", function () { if (data) render(); }); });
  els.clear.addEventListener("click", function () {
    Object.keys(filters).forEach(function (name) { filters[name].value = DEFAULTS[name]; });
    if (data) render();
  });

  function start(force) {
    els.loading.hidden = false;
    els.error.hidden = true;
    els.reload.disabled = true;
    H.load(app.getAttribute("data-user"), force, app.getAttribute("data-version")).then(function (result) {
      data = result;
      var pendingRegion = filters.region.getAttribute("data-pending");
      if (pendingRegion) {
        var o = document.createElement("option");
        o.value = o.textContent = pendingRegion;
        filters.region.appendChild(o);
        filters.region.value = pendingRegion;
        filters.region.removeAttribute("data-pending");
      }
      els.body.hidden = false;
      render();
    }).catch(function (error) {
      els.error.textContent = error.message;
      els.error.hidden = false;
      els.summary.textContent = "We couldn't load your workouts.";
    }).finally(function () {
      els.loading.hidden = true;
      els.reload.disabled = false;
    });
  }

  els.reload.addEventListener("click", function () { start(true); });
  readUrl();
  start(false);
})();

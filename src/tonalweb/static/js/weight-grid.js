// Weight grid: the weight to dial in for each rep count and strength mode that matches a starting 1RM.
//
// The factors come from Tonal's own per-set 1RM estimates (and were checked on the machine): Tonal turns a set's
// base weight into a 1RM with a fixed factor per rep count, the same for every movement, and credits Smart Flex,
// Chains and Eccentric sets a little extra on top. Dividing a 1RM by both factors gives the matching weight.
(function () {
  "use strict";

  var REPS = [6, 8, 10, 12, 15];
  var REP_FACTOR = { 6: 1.1779, 8: 1.2530, 10: 1.3299, 12: 1.4083, 15: 1.5280 };
  var MODES = [
    { code: "", name: "Standard", factor: { 6: 1, 8: 1, 10: 1, 12: 1, 15: 1 } },
    { code: "SF", name: "Smart Flex", factor: { 6: 1.059, 8: 1.066, 10: 1.070, 12: 1.075, 15: 1.077 } },
    { code: "C", name: "Chains", factor: { 6: 1.059, 8: 1.067, 10: 1.071, 12: 1.075, 15: 1.075 } },
    { code: "E", name: "Eccentric", factor: { 6: 1.052, 8: 1.056, 10: 1.057, 12: 1.058, 15: 1.060 } }
  ];
  var MODE_CODES = ["SF", "C", "E"];
  // Sets of more than this many reps (often taken to failure) overstate the 1RM, so they don't start the grid.
  // Neither do warm-ups or drop sets: a drop set lowers the weight partway through, so Tonal's 1RM for it isn't
  // meaningful. Burnouts count, as they do for Best 1RM and PRs (Caleb's call).
  var SKIPPED_MODES = ["W", "D"];
  var MAX_SOURCE_REPS = 15;

  // The weight (whole pounds, as Tonal shows it) that gives this 1RM at this rep count and mode.
  function weightFor(oneRepMax, reps, mode) {
    return Math.round(oneRepMax / (REP_FACTOR[reps] * mode.factor[reps]));
  }

  // A factor for any rep count, for the custom builder, where a set can have any reps. Between the table's rows it
  // is read off a straight line; below 6 reps the line runs to 1 rep = the 1RM itself; above 15 it carries on at the
  // 12-to-15 slope (an estimate: Tonal's table stops at 15). Mode factors hold their end values outside 6–15.
  // extend: true runs the line on past the table's ends (the rep table); false holds the end values (mode factors).
  function factorAt(table, reps, extend) {
    var first = REPS[0], last = REPS[REPS.length - 1];
    if (reps < first) return extend ? 1 + (table[first] - 1) * (reps - 1) / (first - 1) : table[first];
    if (reps > last) {
      if (!extend) return table[last];
      var prev = REPS[REPS.length - 2];
      return table[last] + (table[last] - table[prev]) / (last - prev) * (reps - last);
    }
    for (var i = 1; i < REPS.length; i++) {
      var a = REPS[i - 1], b = REPS[i];
      if (reps <= b) return table[a] + (table[b] - table[a]) * (reps - a) / (b - a);
    }
    return table[last];
  }

  // The weight (whole pounds) that gives this 1RM at any rep count, in the mode with this column code ("" for
  // Standard).
  function weightAtReps(oneRepMax, reps, modeCode) {
    var mode = MODES.find(function (m) { return m.code === (modeCode || ""); }) || MODES[0];
    return Math.round(oneRepMax / (factorAt(REP_FACTOR, reps, true) * factorAt(mode.factor, reps, false)));
  }

  function oneRepMaxFromStandard10(weight) {
    return weight * REP_FACTOR[10];
  }

  // Sets as objects; warm-ups, drop sets, sets without a 1RM and sets of more than 15 reps are left out.
  // repsOf turns a set's logged reps into the reps the grid's rows count (per arm for alternating movements).
  function workingSets(session, repsOf) {
    return (session.setList || []).map(function (s) {
      return { reps: s[0], modes: s[2] || [], oneRepMax: s[4] || 0, base: s[5] || 0, session: session };
    }).filter(function (s) {
      return s.oneRepMax > 0 && repsOf(s) <= MAX_SOURCE_REPS &&
        !s.modes.some(function (m) { return SKIPPED_MODES.indexOf(m) >= 0; });
    });
  }

  function bestOf(sets) {
    return sets.reduce(function (best, s) { return !best || s.oneRepMax > best.oneRepMax ? s : best; }, null);
  }

  // The best set ever, and the best set of the most recent workout that wasn't in recovery mode.
  function sources(sessions, repsOf) {
    repsOf = repsOf || function (set) { return set.reps; };
    var all = [];
    sessions.forEach(function (s) { all = all.concat(workingSets(s, repsOf)); });
    var ordered = sessions.slice().sort(function (a, b) { return (b.date + b.time).localeCompare(a.date + a.time); });
    var last = null;
    for (var i = 0; i < ordered.length && !last; i++) {
      if (!ordered[i].recovery) last = bestOf(workingSets(ordered[i], repsOf));
    }
    return { best: bestOf(all), last: last };
  }

  // The one strength mode a set used, as a column code ("" for Standard), or null when it mixed modes.
  function modeOf(set) {
    var used = set.modes.filter(function (m) { return MODE_CODES.indexOf(m) >= 0; });
    return used.length > 1 ? null : used[0] || "";
  }

  window.TonalWebWeightGrid = {
    REPS: REPS, MODES: MODES, MAX_SOURCE_REPS: MAX_SOURCE_REPS, weightFor: weightFor, oneRepMaxFromStandard10: oneRepMaxFromStandard10,
    weightAtReps: weightAtReps, sources: sources, modeOf: modeOf
  };

  // ---- The card on the movement page ----

  var card = document.getElementById("weight-grid");
  if (!card) return;
  var H = window.TonalWebHistory;
  var alternating = card.getAttribute("data-alternating") === "true";
  var els = {
    source: document.getElementById("wg-source"),
    note: document.getElementById("wg-note"),
    weight: document.getElementById("wg-weight"),
    body: document.querySelector("#wg-table tbody"),
    repsLabel: document.getElementById("wg-reps-label")
  };
  var state = { source: "best", sets: { best: null, last: null }, standard10: null };

  // Alternating movements log both arms' reps together; Tonal's 1RM counts reps per arm.
  function repsOf(set) {
    return alternating ? Math.round(set.reps / 2) : set.reps;
  }

  function describe(set, label) {
    var modeCode = modeOf(set);
    var mode = MODES.find(function (m) { return m.code === modeCode; });
    var modeName = modeCode === null ? set.modes.filter(function (m) { return MODE_CODES.indexOf(m) >= 0; })
      .map(function (c) { return MODES.find(function (m) { return m.code === c; }).name; }).join(" + ")
      : mode.name;
    return label + ": " + repsOf(set) + " reps @ " + H.fmtNumber(set.base, 0) + " lbs, " + modeName + ", " +
      H.fmtDate(set.session.date) + " (estimated 1RM " + H.fmtNumber(set.oneRepMax, 1) + ")";
  }

  function currentOneRepMax() {
    if (state.source === "custom") return oneRepMaxFromStandard10(state.standard10);
    var set = state.sets[state.source];
    return set ? set.oneRepMax : 0;
  }

  function render() {
    var set = state.source === "custom" ? null : state.sets[state.source];
    var oneRepMax = currentOneRepMax();
    if (state.source !== "custom") state.standard10 = oneRepMax ? weightFor(oneRepMax, 10, MODES[0]) : null;

    els.source.querySelectorAll("button").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.getAttribute("data-source") === state.source));
    });
    els.weight.textContent = state.standard10 === null ? "—" : String(state.standard10);
    els.note.textContent = state.source === "custom"
      ? "Adjusted: " + state.standard10 + " lbs for 10 reps in Standard (estimated 1RM " + H.fmtNumber(oneRepMax, 1) + ")"
      : set ? describe(set, state.source === "best" ? "Your best set" : "Your last lift")
        : "No working sets to start from.";

    var markReps = set ? repsOf(set) : null;
    var markMode = set ? modeOf(set) : null;
    var fragment = document.createDocumentFragment();
    REPS.forEach(function (reps) {
      var tr = document.createElement("tr");
      var th = document.createElement("th");
      th.scope = "row";
      th.textContent = reps;
      tr.appendChild(th);
      MODES.forEach(function (mode) {
        var td = document.createElement("td");
        var box = document.createElement("span");
        box.className = "wg-cell";
        if (oneRepMax > 0) {
          var weight = weightFor(oneRepMax, reps, mode);
          box.textContent = weight;
          box.title = reps + " reps in " + mode.name + ": " + weight + " lbs";
          if (reps === markReps && mode.code === markMode) {
            box.className += " wg-cell-source";
            box.title += " (the set this grid starts from)";
          }
        } else {
          box.textContent = "—";
        }
        td.appendChild(box);
        tr.appendChild(td);
      });
      fragment.appendChild(tr);
    });
    els.body.replaceChildren(fragment);
  }

  els.source.addEventListener("click", function (event) {
    var button = event.target.closest("button[data-source]");
    if (!button) return;
    state.source = button.getAttribute("data-source");
    render();
  });

  card.addEventListener("click", function (event) {
    var button = event.target.closest("button[data-step]");
    if (!button || state.standard10 === null) return;
    state.standard10 = Math.max(1, state.standard10 + Number(button.getAttribute("data-step")));
    state.source = "custom";
    render();
  });

  // Called by the movement page once the history has loaded.
  window.TonalWebWeightGrid.show = function (sessions) {
    if (alternating) els.repsLabel.textContent = "Reps per arm";
    state.sets = sources(sessions, repsOf);
    if (!state.sets.best) return;
    card.hidden = false;
    render();
  };
})();

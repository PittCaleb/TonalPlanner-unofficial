// Projected volume: how many pounds a planned workout should add up to at the weights suggested from your best 1RM and
// from your last session. Shared by the custom builder and Plan Workout.
//
// Tonal's volume isn't just weight x reps. Depending on the movement it's a multiple of that (two handles or two sides
// count twice, a two-handled split squat four times, a goblet squat 1.1 times), and no catalog field gives the number.
// It hardly changes from one session of a movement to the next, though, so it's read from your own history.
(function () {
  "use strict";

  var H = window.TonalWebHistory, W = window.TonalWebWeightGrid;
  if (!H || !W) return;

  // How much more volume Tonal gives a set in each weight mode than a Standard one at the same dialed-in weight: the
  // middle of about 150-190 real sessions each. They vary a few percent with how the set was lifted.
  var MODE_VOLUME = { SF: 1.10, C: 1.10, E: 1.11 };
  // A lift done for time has no rep goal, so its reps are guessed at this pace. Caleb's call: his own
  // timed sets run about 2.5 seconds a rep, but he goes a little past the clock, so 3 is the guide for everyone.
  var SECONDS_PER_REP = 3;

  function middle(values) {
    values.sort(function (a, b) { return a - b; });
    return values.length ? values[Math.floor(values.length / 2)] : 0;
  }

  function modeVolume(codes) {
    return codes.reduce(function (most, code) { return Math.max(most, MODE_VOLUME[code] || 1); }, 1);
  }

  // Tonal's volume for a movement as a multiple of weight x logged reps, or 0 if no session shows it. Sessions with
  // only Standard sets give it exactly; the others are the fallback. Drop sets change weight partway, so they're out.
  function multipleOf(sessions) {
    var standard = [], other = [];
    sessions.forEach(function (s) {
      var work = 0, plain = true, usable = s.volume > 0;
      (s.setList || []).forEach(function (set) {
        if (!set[0]) return;
        var weight = set[5] || Math.max(0, set[1] - set[3]), codes = set[2] || [], more = modeVolume(codes);
        if (!weight || codes.indexOf("D") >= 0) usable = false;
        if (more > 1) plain = false;
        work += weight * set[0] * more;
      });
      if (usable && work > 0) (plain ? standard : other).push(s.volume / work);
    });
    return middle(standard.length ? standard : other);
  }

  var known = new WeakMap();   // history entry -> { best, last, multiple }

  function liftsOf(entry, columns, alternating) {
    if (!known.has(entry)) {
      var sessions = H.sessionsOf(entry, columns);
      // Reps per side for alternating movements, as everywhere weights are worked out.
      var from = W.sources(sessions, function (set) { return alternating ? Math.round(set.reps / 2) : set.reps; });
      known.set(entry, { best: from.best, last: from.last, multiple: multipleOf(sessions) });
    }
    return known.get(entry);
  }

  // moves: [{ movementId, alternating, sets: [{ reps (per side) or seconds, mode, pct, level }] }], one per movement
  // per block. history: { byId, columns }. Returns { best, last } in pounds, how many moves needed the time estimate,
  // and how many aren't in the total for want of history. Moves Tonal gives no volume (off the machine, or always
  // timed like planks and marches) add nothing and aren't counted as missing.
  function project(moves, history) {
    var out = { best: 0, last: 0, estimated: 0, missing: 0 };
    moves.forEach(function (move) {
      var entry = history.byId[move.movementId];
      if (entry && (entry.noWeight || entry.timed)) return;
      var lifts = entry && entry.sessions.length ? liftsOf(entry, history.columns, move.alternating) : null;
      if (!lifts || !lifts.best || !lifts.multiple) { out.missing += 1; return; }
      var guessed = false, levels = false;
      move.sets.forEach(function (set) {
        if (set.level) { levels = true; return; }   // Aero works in levels, not pounds
        var reps = set.reps;
        if (!reps && set.seconds) {
          reps = Math.max(1, set.seconds / SECONDS_PER_REP / (move.alternating ? 2 : 1));
          guessed = true;
        }
        if (!reps) return;
        var pounds = function (lift) {
          var weight = Math.round(W.weightAtReps(lift.oneRepMax, reps, set.mode) * (set.pct || 100) / 100);
          return weight * reps * (move.alternating ? 2 : 1) * lifts.multiple * modeVolume([set.mode]);
        };
        out.best += pounds(lifts.best);
        // No last session when every one was in recovery mode; the best set stands in, so the totals cover the same moves.
        out.last += pounds(lifts.last || lifts.best);
      });
      if (guessed) out.estimated += 1;
      if (levels) out.missing += 1;
    });
    return out;
  }

  // What to show: { best, last, notes }, or null when there's nothing worth saying.
  function describe(result) {
    if (!result || (!result.best && !result.missing)) return null;
    var pounds = function (n) {
      return n ? (result.estimated ? "≈ " : "") + H.fmtNumber(Math.round(n / 10) * 10) + " lbs" : "—";
    };
    var notes = [];
    if (result.estimated) {
      notes.push("Approximate: " + result.estimated + (result.estimated === 1 ? " lift" : " lifts") +
        " done for time, estimated at " + SECONDS_PER_REP + " seconds a rep.");
    }
    if (result.missing) {
      notes.push(result.missing + (result.missing === 1 ? " movement" : " movements") + " not counted: no weight history yet.");
    }
    return { best: pounds(result.best), last: pounds(result.last), notes: notes };
  }

  // "Projected volume  1RM 12,400 lbs · Last 11,300 lbs", with any notes under it.
  function element(text, className) {
    function make(tag, name, content) {
      var el = document.createElement(tag);
      if (name) el.className = name;
      if (content) el.textContent = content;
      return el;
    }
    var box = make("div", "projected-volume" + (className ? " " + className : ""));
    var line = make("p", "pv-line");
    line.title = "What this workout should add up to at the suggested weights. Moves done off the machine, and always-timed ones like marches, have no volume on Tonal.";
    line.append(make("span", "pv-label", "Projected volume"), " ", make("span", "pv-source", "1RM "), make("b", "", text.best),
      make("span", "pv-source", " · Last "), make("b", "", text.last));
    box.appendChild(line);
    if (text.notes.length) box.appendChild(make("p", "pv-note muted small", text.notes.join(" ")));
    return box;
  }

  window.TonalWebProjectedVolume = { project: project, describe: describe, element: element, multipleOf: multipleOf };
})();

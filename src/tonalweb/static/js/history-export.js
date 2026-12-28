// Turns the workout history already in this browser into CSV files: workouts with one row per set, or movements with
// one row each. Nothing is sent anywhere: the file is built here and saved straight to the user's downloads.
(function () {
  "use strict";

  var H = window.TonalWebHistory;
  if (!H) return;

  var COLUMNS = ["Date", "Time", "Workout", "Source", "Program", "Week", "Day", "Coach", "Workout minutes",
    "Time under tension (minutes)", "Density (lbs/min)",
    "Movement", "Body region", "Push / pull", "Arm angle", "Accessory", "Muscles",
    "Set", "Reps", "Reps are per side", "Weight (lbs)", "Set type", "Modes",
    "Est. 1RM (lbs)", "1RM PR in this workout"];
  // Set codes from history.py: warm-up and drop set say what kind of set it was; the rest are weight modes.
  var SET_TYPES = { W: "Warm-up", D: "Drop set" };
  var MODES = { SF: "Smart Flex", E: "Eccentric", C: "Chains", R: "Recovery" };

  function field(value) {
    if (value === null || value === undefined) return "";
    if (typeof value === "number") return String(value);
    var text = String(value);
    // A workout name starting with one of these would run as a formula in Excel or Sheets.
    if (/^[=+\-@\t\r]/.test(text)) text = "'" + text;
    return /[",\r\n]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
  }

  function csv(lines) {
    return lines.map(function (line) { return line.map(field).join(","); }).join("\r\n") + "\r\n";
  }

  function named(codes, names) {
    return codes.filter(function (c) { return names[c]; }).map(function (c) { return names[c]; }).join(" + ");
  }

  // One set, from its [reps, heaviest weight, codes, extra weight, 1RM, base weight] summary. The weight is what was
  // dialed in, as Tonal shows it. Reps are per side for one-sided and alternating movements; Tonal logs an alternating
  // movement's two sides together, so those are halved.
  function setFields(set, number, movement, isPr) {
    var weight = weightOf(set);
    var reps = movement.isAlternating ? Math.round(set[0] / 2) : set[0];
    return [number, reps || "", reps && (movement.isAlternating || movement.isTwoSided) ? "Yes" : "", weight || "",
      named(set[2], SET_TYPES) || "Working", named(set[2], MODES), set[4] || "", isPr ? "Yes" : ""];
  }

  function toCsv(data, workouts) {
    var movements = {}, sessions = {};
    data.movements.forEach(function (m) {
      movements[m.id] = m;
      H.sessionsOf(m, data.sessionColumns).forEach(function (s) { sessions[s.activityId + "|" + m.id] = s; });
    });
    var lines = [COLUMNS];
    workouts.forEach(function (w) {
      var start = [w.date, w.time, w.name || "Workout", w.source, w.program, w.week, w.day, w.coach,
        w.duration ? Math.round(w.duration / 60) : "",
        w.timeUnderTension ? Math.round(w.timeUnderTension / 6) / 10 : "",
        w.duration && w.volume ? Math.round(w.volume / (w.duration / 60)) : ""];   // as on the workout page
      var before = lines.length;
      w.movements.forEach(function (id) {
        var m = movements[id], s = sessions[w.id + "|" + id];
        if (!m || !s) return;
        var about = [m.name, m.bodyRegion, m.pushPull, m.armAngle, m.accessory, m.muscleGroups.join(", ")];
        s.setList.forEach(function (set, i) { if (H.setDone(set)) lines.push(start.concat(about, setFields(set, i + 1, m, s.pr))); });
      });
      // A workout with no sets logged still happened, so it keeps a row.
      if (lines.length === before) lines.push(start.concat(new Array(COLUMNS.length - start.length).fill("")));
    });
    return csv(lines);
  }

  // ---- Movements: one row each, with the last time it was done and the best estimated 1RM ----

  var MOVEMENT_COLUMNS = ["Movement", "Body region", "Push / pull", "Arm angle", "Accessory", "Muscles",
    "Reps are per side", "Sessions", "Total volume (lbs)", "First done",
    "Last done", "Last weight (lbs)", "Last reps", "Last weight mode", "Last est. 1RM (lbs)",
    "Best est. 1RM (lbs)", "Best 1RM date", "Best 1RM weight (lbs)", "Best 1RM reps", "Best 1RM weight mode",
    "Best 1RM, last 90 days", "Best 1RM, 90 days before that"];

  function weightOf(set) { return set[5] || Math.max(0, Math.round((set[1] - set[3]) * 10) / 10); }

  // The set that stands for a session: its best 1RM, or its heaviest when Tonal gave none. Warm-ups and drop sets
  // are passed over, as they are for every 1RM in the app, unless there was nothing else.
  function topSet(session) {
    var working = session.setList.filter(function (set) { return !named(set[2], SET_TYPES); });
    return (working.length ? working : session.setList).reduce(function (best, set) {
      if (!best) return set;
      return set[4] > best[4] || (set[4] === best[4] && weightOf(set) > weightOf(best)) ? set : best;
    }, null);
  }

  // [weight, reps, weight mode] of a set; no mode when there was no weight to have one.
  function liftFields(set, movement) {
    if (!set) return ["", "", ""];
    var weight = weightOf(set);
    return [weight || "", (movement.isAlternating ? Math.round(set[0] / 2) : set[0]) || "",
      weight ? named(set[2], MODES) || "Standard" : ""];
  }

  // Best 1RM from one day up to (not including) another. Recovery workouts are light on purpose, so they're left
  // out here as they are from the app's strength trends.
  function bestBetween(sessions, from, to) {
    return sessions.reduce(function (best, s) {
      return s.date >= from && (!to || s.date < to) && !s.recovery ? Math.max(best, s.best1rm || 0) : best;
    }, 0);
  }

  function movementsCsv(data, movements, start) {
    var recent = H.windowStart(90), earlier = H.windowStart(180);
    var lines = [MOVEMENT_COLUMNS];
    movements.forEach(function (m) {
      var all = H.sessionsOf(m, data.sessionColumns);  // oldest first
      var sessions = all.filter(function (s) { return !start || s.date >= start; });
      var last = sessions[sessions.length - 1], best = null, volume = 0;
      sessions.forEach(function (s) {
        volume += s.volume || 0;
        if (s.best1rm > 0 && (!best || s.best1rm > best.best1rm)) best = s;
      });
      lines.push([m.name, m.bodyRegion, m.pushPull, m.armAngle, m.accessory, m.muscleGroups.join(", "),
        m.isAlternating || m.isTwoSided ? "Yes" : "", sessions.length, volume || "", last ? sessions[0].date : "",
        last ? last.date : ""].concat(
        liftFields(last && topSet(last), m), [last && last.best1rm || ""],
        best ? [best.best1rm, best.date] : ["", ""], liftFields(best && topSet(best), m),
        [bestBetween(all, recent) || "", bestBetween(all, earlier, recent) || ""]));
    });
    return csv(lines);
  }

  // The signed-in person's name as part of a file name, so exports from people sharing a computer can be told apart:
  // lowercase, with accented letters kept and anything a file name might not allow left out. Empty if nothing is left.
  function namePart(name) {
    return (name || "").normalize("NFC").toLowerCase().replace(/['\u2019]/g, "")
      .replace(/[^\p{L}\p{M}\p{N}]+/gu, "-").replace(/^-+|-+$/g, "");
  }

  function save(kind, text) {
    // The leading mark tells Excel the file is UTF-8, so accented names come through.
    var blob = new Blob(["\ufeff" + text], { type: "text/csv;charset=utf-8" });
    var today = new Date(), who = namePart(document.body.getAttribute("data-name"));
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = kind + (who ? "-" + who : "") + "-" + today.getFullYear() + "-" + String(today.getMonth() + 1).padStart(2, "0") +
      "-" + String(today.getDate()).padStart(2, "0") + ".csv";
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }

  window.TonalWebExport = {
    workouts: function (data, workouts) { save("tonal-workouts", toCsv(data, workouts)); },
    movements: function (data, movements, start) { save("tonal-movements", movementsCsv(data, movements, start)); }
  };
})();

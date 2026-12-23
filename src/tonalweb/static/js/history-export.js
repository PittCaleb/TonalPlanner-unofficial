// Turns the workout history already in this browser into a CSV file, one row per set. Nothing is sent anywhere:
// the file is built here and saved straight to the user's downloads.
(function () {
  "use strict";

  var H = window.TonalWebHistory;
  if (!H) return;

  var COLUMNS = ["Date", "Time", "Workout", "Source", "Program", "Week", "Day", "Coach", "Workout minutes",
    "Movement", "Body region", "Muscles", "Set", "Reps", "Reps are per side", "Weight (lbs)", "Set type", "Modes",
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

  function named(codes, names) {
    return codes.filter(function (c) { return names[c]; }).map(function (c) { return names[c]; }).join(" + ");
  }

  // One set, from its [reps, heaviest weight, codes, extra weight, 1RM, base weight] summary. The weight is what was
  // dialed in, as Tonal shows it. Reps are per side for one-sided and alternating movements; Tonal logs an alternating
  // movement's two sides together, so those are halved.
  function setFields(set, number, movement, isPr) {
    var weight = set[5] || Math.max(0, Math.round((set[1] - set[3]) * 10) / 10);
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
        w.duration ? Math.round(w.duration / 60) : ""];
      var before = lines.length;
      w.movements.forEach(function (id) {
        var m = movements[id], s = sessions[w.id + "|" + id];
        if (!m || !s) return;
        var about = [m.name, m.bodyRegion, m.muscleGroups.join(", ")];
        s.setList.forEach(function (set, i) { lines.push(start.concat(about, setFields(set, i + 1, m, s.pr))); });
      });
      // A workout with no sets logged still happened, so it keeps a row.
      if (lines.length === before) lines.push(start.concat(new Array(COLUMNS.length - start.length).fill("")));
    });
    return lines.map(function (line) { return line.map(field).join(","); }).join("\r\n") + "\r\n";
  }

  function download(data, workouts) {
    // The leading mark tells Excel the file is UTF-8, so accented names come through.
    var blob = new Blob(["\ufeff" + toCsv(data, workouts)], { type: "text/csv;charset=utf-8" });
    var today = new Date();
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "tonal-workouts-" + today.getFullYear() + "-" + String(today.getMonth() + 1).padStart(2, "0") +
      "-" + String(today.getDate()).padStart(2, "0") + ".csv";
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }

  window.TonalWebExport = { toCsv: toCsv, download: download };
})();

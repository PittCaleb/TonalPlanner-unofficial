// Adds new workouts to a history the browser already has. The result is what a full reload would give: the server
// can't mark PRs without the older workouts, so that's done here, on the same unrounded 1RMs it uses.
(function () {
  "use strict";

  function when(workout) { return workout.date + " " + workout.time; }

  // update: /api/history-update's answer. Returns the new history, leaving `history` as it was, or null if the
  // update doesn't simply follow on from it (then everything has to be read again).
  function merge(history, update) {
    if (String(history.version) !== String(update.version) || history.userId !== update.userId) return null;
    var newest = history.workouts[0], added = update.workouts;   // both newest first
    var PR = history.sessionColumns.indexOf("pr"), ACTIVITY = history.sessionColumns.indexOf("activityId");
    // Everything is in date order, so a workout from before the newest one would belong somewhere in the middle.
    if (!newest || !added.length || when(added[added.length - 1]) < when(newest)) return null;

    var old = {}, seen = {}, prs = {};   // prs: activity id -> {movement id: true}
    history.movements.forEach(function (m) { old[m.id] = m; });

    var movements = update.movements.map(function (fresh) {
      var before = old[fresh.id], best = before && before.best !== undefined ? before.best : null;
      seen[fresh.id] = true;
      var sessions = fresh.sessions.map(function (row, i) {
        var value = fresh.bests[i], isPr = best !== null && value > best;
        if (value > 0) best = Math.max(best || 0, value);
        if (isPr) (prs[row[ACTIVITY]] = prs[row[ACTIVITY]] || {})[fresh.id] = true;
        row = row.slice();
        row[PR] = isPr;
        return row;
      });
      var merged = Object.assign({}, fresh, { sessions: (before ? before.sessions : []).concat(sessions), best: best });
      delete merged.bests;
      return merged;
    });
    // Movements Tonal has dropped from its catalog keep what's known about them.
    history.movements.forEach(function (m) { if (!seen[m.id]) movements.push(m); });
    movements.sort(function (a, b) {
      var x = a.name.toLowerCase(), y = b.name.toLowerCase();
      return b.sessions.length - a.sessions.length || (x < y ? -1 : x > y ? 1 : a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
    });

    var workouts = added.map(function (w) {
      return Object.assign({}, w, { prs: w.movements.filter(function (id) { return prs[w.id] && prs[w.id][id]; }) });
    }).concat(history.workouts);

    var result = Object.assign({}, history, {
      movements: movements, workouts: workouts, workoutCount: workouts.length,
      firstDate: history.firstDate || update.firstDate, lastDate: update.lastDate || history.lastDate
    });
    if (update.check) result.check = update.check; else delete result.check;
    return result;
  }

  window.TonalWebHistoryMerge = { merge: merge };
})();

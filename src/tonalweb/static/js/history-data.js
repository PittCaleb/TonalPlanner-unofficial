// Loads movement history from TonalWeb's server and keeps it in this browser tab only
// (sessionStorage), so moving between the table and a movement page doesn't re-read Tonal.
(function () {
  "use strict";

  var PREFIX = "tw-history:";

  function storageKey(userId) { return PREFIX + userId; }

  function readCache(userId) {
    try {
      var raw = window.sessionStorage.getItem(storageKey(userId));
      return raw ? JSON.parse(raw) : null;
    } catch (e) { return null; }
  }

  function writeCache(userId, data) {
    try { window.sessionStorage.setItem(storageKey(userId), JSON.stringify(data)); }
    catch (e) { /* Too big for this tab's storage: it just reloads next time. */ }
  }

  function clearAll() {
    try {
      for (var i = window.sessionStorage.length - 1; i >= 0; i--) {
        var key = window.sessionStorage.key(i);
        if (key && key.indexOf(PREFIX) === 0) window.sessionStorage.removeItem(key);
      }
    } catch (e) { /* storage unavailable */ }
  }

  // A copy saved by an older version of TonalWeb is missing newer fields, so it's refetched.
  function load(userId, force, version) {
    if (!force) {
      var cached = readCache(userId);
      if (cached && cached.userId === userId && String(cached.version) === String(version)) return Promise.resolve(cached);
    }
    return fetch("/api/movement-history", { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (response) {
        if (response.status === 401) {
          clearAll();
          window.location.href = "/login";
          throw new Error("Your session ended. Please sign in again.");
        }
        if (!response.ok) throw new Error("We couldn't reach Tonal just now. Try again in a minute.");
        return response.json();
      })
      .then(function (data) {
        data.loadedAt = new Date().toISOString();
        writeCache(userId, data);
        return data;
      });
  }

  // Session rows come as compact arrays; this names their columns.
  function sessionsOf(movement, columns) {
    return movement.sessions.map(function (row) {
      var s = {};
      for (var i = 0; i < columns.length; i++) s[columns[i]] = row[i];
      return s;
    });
  }

  function isoDay(date) {
    var m = String(date.getMonth() + 1).padStart(2, "0");
    var d = String(date.getDate()).padStart(2, "0");
    return date.getFullYear() + "-" + m + "-" + d;
  }

  // "all" or a number of days back from today, as the earliest YYYY-MM-DD to include.
  function windowStart(range) {
    if (!range || range === "all") return "";
    var start = new Date();
    start.setDate(start.getDate() - Number(range) + 1);
    return isoDay(start);
  }

  var numberFormat = new Intl.NumberFormat();
  function fmtNumber(value, digits) {
    if (value === null || value === undefined || value === "" || isNaN(value)) return "—";
    return digits ? Number(value).toFixed(digits) : numberFormat.format(Math.round(value));
  }

  function fmtDate(iso, long) {
    if (!iso) return "—";
    var parts = iso.split("-");
    var date = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    return date.toLocaleDateString(undefined, long
      ? { year: "numeric", month: "long", day: "numeric" }
      : { year: "numeric", month: "short", day: "numeric" });
  }

  function fmtDuration(seconds) {
    if (!seconds) return "—";
    var minutes = Math.round(seconds / 60);
    var hours = Math.floor(minutes / 60);
    return hours ? hours + "h " + String(minutes % 60).padStart(2, "0") + "m" : minutes + "m";
  }

  // Tonal's catalog records (coaches, programs) as JSON; a 401 sends you to sign in.
  function getJson(url) {
    return fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } }).then(function (response) {
      if (response.status === 401) {
        clearAll();
        window.location.href = "/login";
        throw new Error("Your session ended. Please sign in again.");
      }
      if (!response.ok) throw new Error("We couldn't reach Tonal just now. Try again in a minute.");
      return response.json();
    });
  }

  // Which of a program's sessions these workouts did: {session workout id: [workouts, newest first]}.
  // Matches on the workout itself, falling back to its week and day when Tonal has reissued the program.
  function sessionsDone(program, workouts) {
    var sessions = (program && program.sessions) || [];
    var ids = {};
    sessions.forEach(function (s) { ids[s.workoutId] = true; });
    var done = {};
    workouts.forEach(function (w) {
      var key = w.workoutId;
      if (!ids[key]) {
        var match = sessions.find(function (s) { return s.week === w.week && s.day === w.day; });
        if (match) key = match.workoutId;
      }
      (done[key] = done[key] || []).push(w);
    });
    return done;
  }

  window.TonalWebHistory = {
    sessionsDone: sessionsDone,
    fmtDuration: fmtDuration,
    getJson: getJson,
    load: load,
    clearAll: clearAll,
    sessionsOf: sessionsOf,
    windowStart: windowStart,
    fmtNumber: fmtNumber,
    fmtDate: fmtDate
  };
})();

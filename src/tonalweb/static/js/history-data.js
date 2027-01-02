// Loads movement history from Tonal Planner's server and keeps it in this browser tab
// (sessionStorage), so moving between the table and a movement page doesn't re-read Tonal.
// A new tab borrows the copy an open Tonal Planner tab already has (see site.js) instead of reloading.
// Unless it's turned off in Settings, a copy also stays in this browser between visits (saved-history.js).
// A copy from before this sign-in is shown at once, then one small request asks whether there's anything
// newer. New workouts come back in the answer and are added to the copy (history-merge.js), behind the page; the
// whole history loads again only when an older workout changed, or once a week.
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

  // ---- Kept between visits, and checked once per sign-in ----

  var CHECKED = "tw-checked:";                // + userId: the sign-in this tab last checked its copy in
  var FULL_RELOAD_MS = 7 * 24 * 3600 * 1000;  // renames and the like don't show up in the check
  var Saved = window.TonalWebSavedHistory;

  function saving() { return !!Saved && document.body.getAttribute("data-save-history") === "1"; }
  function signIn() { return document.body.getAttribute("data-sign-in") || ""; }

  function isChecked(userId) {
    try { return window.sessionStorage.getItem(CHECKED + userId) === signIn(); } catch (e) { return true; }
  }

  function setChecked(userId) {
    try { window.sessionStorage.setItem(CHECKED + userId, signIn()); } catch (e) { /* checked again next page */ }
  }

  // data.check is missing when part of it couldn't be read from Tonal: fine to show, but not worth keeping.
  function save(userId, data) {
    return saving() && data.check ? Saved.put(userId, data) : Promise.resolve();
  }

  function fromSaved(userId, version) {
    if (!saving()) return Promise.resolve(null);
    return Saved.get(userId).then(function (data) {
      if (!data || data.userId !== userId || String(data.version) !== String(version) || !data.check) return null;
      writeCache(userId, data);
      return data;
    });
  }

  // Hands the page its copy now, and looks for anything newer behind it.
  function current(userId, version, data) {
    if (saving()) Saved.has(userId).then(function (there) { if (!there) save(userId, data); });
    if (isChecked(userId)) announce(data); else lookForNew(userId, version, data);
    return data;
  }

  // For anything that has to wait until the history is up to date, not just a copy that's still being checked.
  function announce(data) { window.dispatchEvent(new CustomEvent("tw-history-latest", { detail: data })); }

  function lookForNew(userId, version, data) {
    if (!data.check) return;
    var old = Date.now() - new Date(data.fullAt).getTime() > FULL_RELOAD_MS;
    var url = "/api/history-update?count=" + data.check.count + "&last=" + encodeURIComponent(data.check.last);
    (old ? Promise.resolve({ full: true }) : fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (response) { return response.ok ? response.json() : null; })
    ).then(function (answer) {
      if (!answer) return null;   // couldn't check: the next page tries again
      if (answer.current) { setChecked(userId); announce(data); return null; }
      var merged = answer.full ? null : window.TonalWebHistoryMerge.merge(data, answer);
      if (merged) {
        merged.loadedAt = new Date().toISOString();
        keep(userId, merged);
        forgetTotals(userId);
        offerNew(answer.added === 1 ? "1 new workout loaded." : answer.added + " new workouts loaded.");
        return null;
      }
      return fetchHistory(userId, version, true).then(function (fresh) {
        forgetTotals(userId);
        if (!fresh.check || fresh.check.count !== data.check.count || fresh.check.last !== data.check.last) {
          offerNew("Your Tonal history has changed.");
        }
      });
    }).catch(function () { /* the page already has a copy to show */ });
  }

  // The latest history, for this tab and the next visit.
  function keep(userId, data) {
    writeCache(userId, data);
    setChecked(userId);
    save(userId, data);
    announce(data);
  }

  // The volume and strength pages keep small totals of their own, now out of date.
  function forgetTotals(userId) {
    ["volume:", "score:"].forEach(function (kind) {
      try { window.sessionStorage.removeItem(PREFIX + kind + userId); } catch (e) { /* storage unavailable */ }
    });
  }

  function offerNew(message) {
    var box = document.createElement("div");
    box.className = "history-toast";
    box.setAttribute("role", "status");
    var text = document.createElement("span");
    text.textContent = message;
    var show = document.createElement("button");
    show.type = "button";
    show.className = "btn btn-primary btn-tiny";
    show.textContent = "Show the latest";
    show.addEventListener("click", function () { window.location.reload(); });
    box.appendChild(text);
    box.appendChild(show);
    document.body.appendChild(box);
  }

  function clearAll() {
    try {
      for (var i = window.sessionStorage.length - 1; i >= 0; i--) {
        var key = window.sessionStorage.key(i);
        if (key && key.indexOf(PREFIX) === 0) window.sessionStorage.removeItem(key);
      }
    } catch (e) { /* storage unavailable */ }
  }

  // ---- Sharing with other open tabs ----
  // A new tab asks the others for their copy before reading Tonal again. If another tab is still
  // loading, this one waits for it rather than starting a second load. Same origin only, nothing kept.

  var channel = window.BroadcastChannel ? new window.BroadcastChannel("tonalweb") : null;
  var ASK_MS = 300;          // how long to wait for an answer from another tab
  var WAIT_FOR_LOAD_MS = 60000;
  var loading = {};          // userId -> version this tab is fetching right now
  var asked = {};            // userId -> another tab is waiting for this tab's load

  if (channel) {
    channel.addEventListener("message", function (event) {
      var msg = event.data || {};
      if (msg.type === "want" && loading[msg.userId] !== undefined && String(loading[msg.userId]) === String(msg.version)) {
        asked[msg.userId] = true;
        channel.postMessage({ type: "loading", id: msg.id, userId: msg.userId, version: msg.version });
      }
    });
  }

  function askOtherTabs(userId, version) {
    if (!channel) return Promise.resolve(null);
    return new Promise(function (resolve) {
      var id = Math.random().toString(36).slice(2);
      var done = false;
      var timer = window.setTimeout(finish, ASK_MS);
      function finish(raw) {
        if (done) return;
        done = true;
        window.clearTimeout(timer);
        channel.removeEventListener("message", onMessage);
        resolve(raw || null);
      }
      function onMessage(event) {
        var msg = event.data || {};
        if (msg.userId !== userId || String(msg.version) !== String(version)) return;
        if (msg.type === "have" && (msg.id === id || msg.id === "*")) finish(msg.raw);
        else if (msg.type === "loading" && msg.id === id) {
          window.clearTimeout(timer);
          timer = window.setTimeout(finish, WAIT_FOR_LOAD_MS);
        }
      }
      channel.addEventListener("message", onMessage);
      channel.postMessage({ type: "want", id: id, userId: userId, version: version });
    });
  }

  function fromOtherTab(userId, version) {
    return askOtherTabs(userId, version).then(function (raw) {
      if (!raw) return null;
      try {
        var data = JSON.parse(raw);
        if (data.userId !== userId || String(data.version) !== String(version)) return null;
        try { window.sessionStorage.setItem(storageKey(userId), raw); } catch (e) { /* too big: kept in memory only */ }
        return data;
      } catch (e) { return null; }
    });
  }

  // A copy saved by an older version of Tonal Planner is missing newer fields, so it's refetched.
  function load(userId, force, version) {
    if (!force) {
      var cached = readCache(userId);
      if (cached && cached.userId === userId && String(cached.version) === String(version)) {
        return Promise.resolve(current(userId, version, cached));
      }
      return fromOtherTab(userId, version).then(function (shared) {
        return shared || fromSaved(userId, version);
      }).then(function (found) {
        return found ? current(userId, version, found) : fetchHistory(userId, version);
      });
    }
    return fetchHistory(userId, version);
  }

  // quiet: behind a page that already has a copy, so an ended session is left for the next page to notice.
  function fetchHistory(userId, version, quiet) {
    loading[userId] = version;
    return fetch("/api/movement-history", { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (response) {
        if (response.status === 401 && !quiet) {
          clearAll();
          window.location.href = "/login";
          throw new Error("Your session ended. Please sign in again.");
        }
        if (!response.ok) throw new Error("We couldn't reach Tonal just now. Try again in a minute.");
        return response.json();
      })
      .then(function (data) {
        data.loadedAt = data.fullAt = new Date().toISOString();   // fullAt stays when workouts are added later
        keep(userId, data);
        delete loading[userId];
        if (asked[userId] && channel) {
          delete asked[userId];
          channel.postMessage({ type: "have", id: "*", userId: userId, version: version, raw: JSON.stringify(data) });
        }
        return data;
      }, function (error) {
        delete loading[userId];
        delete asked[userId];
        throw error;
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

  // Sets with no reps carry a 7th value: null when the set wasn't done, else the seconds it was done for (0: unknown).
  function setDone(set) { return set[0] > 0 || (set[6] !== null && set[6] !== undefined); }
  function repsText(set) { return set[0] ? String(set[0]) : set[6] ? set[6] + "s" : "timed"; }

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

  // Short times to the second: "45s", "4:30" or "1:05:00".
  function fmtClock(seconds) {
    if (!seconds) return "—";
    var s = Math.round(seconds), minutes = Math.floor(s / 60), hours = Math.floor(minutes / 60);
    if (!minutes) return s + "s";
    var rest = ":" + String(s % 60).padStart(2, "0");
    return hours ? hours + ":" + String(minutes % 60).padStart(2, "0") + rest : minutes + rest;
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
    fmtClock: fmtClock,
    getJson: getJson,
    load: load,
    clearAll: clearAll,
    sessionsOf: sessionsOf,
    setDone: setDone,
    repsText: repsText,
    windowStart: windowStart,
    fmtNumber: fmtNumber,
    fmtDate: fmtDate
  };
})();

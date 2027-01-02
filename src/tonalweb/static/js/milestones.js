// Milestones of total weight lifted: where each one falls in the workout history (shared with the Volume page), and the
// celebration on the dashboard after you reach one. The server says which milestone and what day, from Tonal's own live
// totals, so it opens right away; the workout that did it, and how long it took, are added once the history is up to date.
(function () {
  "use strict";

  var DAY = 86400000;
  function dayNumber(t) { return Math.floor(t / DAY); }

  // Every workout with volume, oldest first, carrying the running total.
  function build(workouts, total) {
    var rows = workouts.filter(function (w) { return w.volume > 0 && w.date; }).map(function (w) {
      var hm = (w.time || "12:00").split(":");
      return { t: Date.parse(w.date + "T00:00:00Z") + (+hm[0] * 60 + +hm[1]) * 60000, vol: w.volume, id: w.id, name: w.name };
    }).filter(function (e) { return !isNaN(e.t); });
    rows.sort(function (a, b) { return a.t - b.t; });
    var sum = rows.reduce(function (a, e) { return a + e.vol; }, 0);
    // Tonal's lifetime total runs a fraction of a percent off the sum of its per-workout volumes; scaling the line
    // to end on it keeps the milestones in step with the dashboard. A big gap means something else, so it's left alone.
    var scale = total && sum && Math.abs(total / sum - 1) < 0.05 ? total / sum : 1;
    var cum = 0;
    rows.forEach(function (e, i) { cum += e.vol * scale; e.cum = cum; e.index = i; });
    return { entries: rows, sum: sum, scale: scale };
  }

  // The first workout at or past each milestone, with the days and workouts it took from the one before.
  function reached(entries, step) {
    var out = [];
    if (!entries.length) return out;
    // Adding up fractions can land a hair under a total that's exactly on a milestone.
    var last = entries[entries.length - 1].cum + 0.01, prev = null, i = 0;
    for (var target = step; target <= last; target += step) {
      while (entries[i].cum + 0.01 < target) i++;
      var e = entries[i];
      out.push({ target: target, entry: e, days: dayNumber(e.t) - dayNumber(prev ? prev.entry.t : entries[0].t),
        workouts: prev ? e.index - prev.entry.index : e.index + 1, lifted: e.cum - (prev ? prev.entry.cum : 0) });
      prev = out[out.length - 1];
    }
    return out;
  }

  window.TonalWebMilestones = { build: build, reached: reached };

  // ---- The celebration ----

  var box = window.document && document.getElementById("milestone-party");
  if (!box) return;

  // Which one this browser last celebrated, for each Tonal account.
  var KEY = "tw-milestone:" + box.getAttribute("data-user");
  var target = Number(box.getAttribute("data-target")), step = Number(box.getAttribute("data-step"));
  var total = Number(box.getAttribute("data-total")), day = box.getAttribute("data-date");

  function seen() { try { return Number(window.localStorage.getItem(KEY)) || 0; } catch (e) { return 0; } }
  if (!(target > seen())) return;

  function plural(n, word) { return n.toLocaleString("en-US") + " " + word + (n === 1 ? "" : "s"); }

  function throwConfetti() {
    var holder = document.getElementById("milestone-confetti");
    for (var i = 0; i < 90; i++) {
      var piece = document.createElement("i");
      piece.className = "paper-" + i % 5;
      piece.style.left = Math.random() * 100 + "%";
      piece.style.animationDelay = Math.random() * 1.6 + "s";
      piece.style.animationDuration = 2.6 + Math.random() * 2.2 + "s";
      holder.appendChild(piece);
    }
  }

  // Only when the history puts this milestone on the same day Tonal's totals do: a copy missing the newest workout,
  // say, would name the wrong one.
  function addDetails(history) {
    var found = reached(build(history.workouts || [], total).entries, step).filter(function (m) { return m.target === target; })[0];
    if (!found || new Date(found.entry.t).toISOString().slice(0, 10) !== day) return;
    var which = document.getElementById("milestone-workout");
    which.textContent = "The workout that did it: ";
    var link = document.createElement("a");
    link.href = "/workouts/" + encodeURIComponent(found.entry.id);
    link.textContent = found.entry.name || "your workout";
    which.appendChild(link);
    document.getElementById("milestone-took").textContent =
      (target === step ? "Your first " : "The last ") + step.toLocaleString("en-US") + " lbs took " +
      plural(found.days, "day") + " and " + plural(found.workouts, "workout") + ".";
  }
  window.addEventListener("tw-history-latest", function (event) { addDetails(event.detail); });

  // It comes back on the next visit until it's closed. The Escape key and the workout's link close it too.
  box.addEventListener("close", function () {
    try { window.localStorage.setItem(KEY, String(target)); } catch (e) { /* no storage: it shows again next time */ }
  });
  box.addEventListener("click", function (event) { if (event.target.closest("a, [data-close]")) box.close(); });

  function open() { throwConfetti(); box.showModal(); }
  var notice = document.getElementById("privacy-notice");   // that one goes first
  if (notice) notice.addEventListener("close", open, { once: true }); else open();
})();

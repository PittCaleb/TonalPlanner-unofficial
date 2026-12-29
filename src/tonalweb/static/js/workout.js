// Adds what only the whole history knows to a workout page: its name, PR badges, and how
// each movement compared with the last time you did it.
(function () {
  "use strict";

  var H = window.TonalWebHistory;
  var app = document.getElementById("workout-app");
  if (!app || !H) return;

  var activityId = app.getAttribute("data-activity");

  // Keep the workouts table's filters when going back.
  var back = document.getElementById("back-link");
  if (back && document.referrer) {
    try {
      var ref = new URL(document.referrer);
      if (ref.origin === window.location.origin && ref.pathname === "/workouts") back.href = "/workouts" + ref.search;
    } catch (e) { /* ignore */ }
  }

  function badge(text, title) {
    var span = document.createElement("span");
    span.className = "delta delta-pr";
    span.textContent = text;
    if (title) span.title = title;
    return span;
  }

  function delta(now, before, digits, unit) {
    var span = document.createElement("span");
    if (!before || !now) { span.textContent = ""; return span; }
    var diff = now - before;
    var pct = Math.round((diff / before) * 100);
    span.className = diff > 0 ? "up" : diff < 0 ? "down" : "";
    span.textContent = (diff > 0 ? "+" : diff < 0 ? "−" : "±") + H.fmtNumber(Math.abs(diff), digits) + (unit || "") +
      (pct ? " (" + (pct > 0 ? "+" : "−") + Math.abs(pct) + "%)" : "");
    return span;
  }

  function setsText(setList) {
    return (setList || []).filter(function (s) { return (s[2] || []).indexOf("W") < 0 && H.setDone(s); })
      .map(function (s) {
        var weight = Math.round(s[5] || Math.max(0, s[1] - (s[3] || 0)));
        return H.repsText(s) + (weight ? " @ " + weight : "");
      }).join(", ");
  }

  // Uses the history this tab already holds, or loads it in the background; the page is
  // complete without it.
  H.load(app.getAttribute("data-user"), false, app.getAttribute("data-version")).then(function (data) {
    var workout = (data.workouts || []).find(function (w) { return w.id === activityId; });
    if (workout && workout.name) {
      var title = document.getElementById("workout-name");
      if (title && title.textContent.trim() === "Workout") {
        title.textContent = workout.name;
        document.title = workout.name + " · Tonal Planner (unofficial)";
      }
    }
    var tags = document.getElementById("workout-tags");
    if (workout && tags && !tags.children.length) {
      [workout.type, workout.targetArea, workout.level].filter(Boolean).forEach(function (t, i) {
        var li = document.createElement("li");
        li.className = i ? "tag" : "tag tag-strong";
        li.textContent = t;
        tags.appendChild(li);
      });
    }
    var byline = document.getElementById("workout-byline");
    if (workout && byline && byline.hidden && (workout.program || workout.coach)) {
      var addPart = function (label, value, filter) {
        if (!value) return;
        if (byline.children.length) byline.appendChild(document.createTextNode(" · "));
        var part = document.createElement("span");
        part.appendChild(document.createTextNode(label + " "));
        var link = document.createElement(filter ? "a" : "b");
        link.textContent = value;
        if (filter) {
          link.href = filter === "coach" && workout.coachId ? "/coaches/" + encodeURIComponent(workout.coachId)
            : filter === "program" && workout.programId ? "/programs/" + encodeURIComponent(workout.programId)
            : "/workouts?" + new URLSearchParams([[filter, value]]).toString();
          link.title = "Every workout " + (filter === "coach" ? "with " : "in ") + value;
        }
        part.appendChild(link);
        byline.appendChild(part);
      };
      addPart("Program", workout.program, "program");
      addPart("Coach", workout.coach, "coach");
      byline.hidden = false;
    }
    if (workout && workout.prs.length) {
      var prNote = document.getElementById("workout-prs");
      if (prNote) prNote.textContent = workout.prs.length + " 1RM PR" + (workout.prs.length > 1 ? "s" : "");
    }

    var cols = data.sessionColumns;
    var idx = {};
    cols.forEach(function (c, i) { idx[c] = i; });
    var byId = {};
    data.movements.forEach(function (m) { byId[m.id] = m; });

    document.querySelectorAll(".workout-movement[data-movement]").forEach(function (section) {
      var movement = byId[section.getAttribute("data-movement")];
      if (!movement) return;
      var sessions = movement.sessions;
      var at = -1;
      for (var i = 0; i < sessions.length; i++) if (sessions[i][idx.activityId] === activityId) { at = i; break; }
      if (at < 0) return;
      var now = sessions[at];

      var badges = section.querySelector(".wm-badges");
      if (now[idx.pr]) badges.appendChild(badge("1RM PR", "A new best estimated 1RM for this movement"));
      var bestVolume = sessions.slice(0, at).reduce(function (m, s) { return Math.max(m, s[idx.volume]); }, 0);
      if (at > 0 && now[idx.volume] > bestVolume) badges.appendChild(badge("Volume PR", "Your biggest session of this movement so far"));

      var compare = section.querySelector(".wm-compare");
      if (at === 0) {
        compare.textContent = "First time you did this movement on Tonal.";
        compare.hidden = false;
        return;
      }
      if (movement.noWeight) {
        // Off the machine there's no weight, volume or 1RM to compare.
        var before = document.createElement("a");
        before.href = "/workouts/" + encodeURIComponent(sessions[at - 1][idx.activityId]);
        before.textContent = H.fmtDate(sessions[at - 1][idx.date]);
        compare.replaceChildren("Off the machine, so there's no weight to compare. Last time, ", before,
          " · session " + (at + 1) + " of " + sessions.length + ".");
        compare.hidden = false;
        return;
      }
      // Compare with the last regular session: recovery-mode sessions are light on purpose, and a session
      // with no working sets (only the warm-up, or nothing done) has nothing to compare.
      var isRecovery = function (row) { return idx.recovery !== undefined && !!row[idx.recovery]; };
      var worked = function (row) {
        return (row[idx.setList] || []).some(function (s) {
          return (movement.timed ? H.setDone(s) : s[0] > 0) && (s[2] || []).indexOf("W") < 0;
        });
      };
      var prev = null, skipped = 0;
      for (var p = at - 1; p >= 0; p--) {
        if (!isRecovery(sessions[p]) && worked(sessions[p])) { prev = sessions[p]; break; }
        if (isRecovery(sessions[p])) skipped++;
      }
      var counter = " · session " + (at + 1) + " of " + sessions.length + ".";
      compare.replaceChildren();
      if (!prev) {
        compare.textContent = isRecovery(now)
          ? "Recovery mode, so not compared. No regular session of this movement before this one" + counter
          : "Nothing earlier to compare: the earlier sessions of this movement were recovery mode or warm-up only" + counter;
        compare.hidden = false;
        return;
      }
      var link = document.createElement("a");
      link.href = "/workouts/" + encodeURIComponent(prev[idx.activityId]);
      link.textContent = H.fmtDate(prev[idx.date]);
      var prevText = ": " + (setsText(prev[idx.setList]) || "no working sets");
      if (isRecovery(now) || !worked(now)) {
        compare.appendChild(document.createTextNode((isRecovery(now) ? "Recovery mode, so not compared." :
          "No working sets this time, so not compared.") + " Last regular session, "));
        compare.appendChild(link);
        compare.appendChild(document.createTextNode(prevText + counter));
        compare.hidden = false;
        return;
      }
      compare.appendChild(document.createTextNode(skipped ? "Last regular session, " : "Last time, "));
      compare.appendChild(link);
      if (movement.timed) {
        // No volume or 1RM to compare: Tonal has neither for a movement done for time.
        compare.appendChild(document.createTextNode(prevText + ". Heaviest "));
        compare.appendChild(delta(now[idx.maxWeight], prev[idx.maxWeight], 1, " lbs"));
        compare.appendChild(document.createTextNode(" · time "));
        compare.appendChild(delta(now[idx.seconds], prev[idx.seconds], 0, "s"));
      } else {
        compare.appendChild(document.createTextNode(prevText + ". Volume "));
        compare.appendChild(delta(now[idx.volume], prev[idx.volume], 0, " lbs"));
        compare.appendChild(document.createTextNode(" · best 1RM "));
        compare.appendChild(delta(now[idx.best1rm], prev[idx.best1rm], 1));
      }
      if (skipped) compare.appendChild(document.createTextNode(" · skipped " + skipped + " recovery-mode session" + (skipped === 1 ? "" : "s")));
      compare.appendChild(document.createTextNode(counter));
      compare.hidden = false;
    });
  }).catch(function () { /* The page is complete without history; comparisons just don't appear. */ });
})();

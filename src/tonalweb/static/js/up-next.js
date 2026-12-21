// Dashboard "Up next": the next planned workouts on the user's Tonal calendar (their program's sessions and
// anything scheduled; not Tonal's suggestions or Daily Lift), each linking to its Plan Workout page.
// One calendar request per dashboard visit; the section stays hidden if there's nothing planned or it fails.
(function () {
  "use strict";

  var box = document.getElementById("up-next");
  var grid = document.getElementById("up-next-grid");
  if (!box || !grid) return;

  var MAX_MOVES = 8;

  function isoLocal(d) {
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }

  function whenLabel(iso) {
    var today = new Date();
    var tomorrow = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1);
    if (iso === isoLocal(today)) return "Today";
    if (iso === isoLocal(tomorrow)) return "Tomorrow";
    var parts = iso.split("-").map(Number);
    return new Date(parts[0], parts[1] - 1, parts[2])
      .toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
  }

  function minutes(seconds) {
    return seconds ? Math.round(seconds / 60) + " min" : "";
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  }

  function card(w) {
    var node = el(w.inLibrary ? "a" : "div", "up-card");
    if (w.inLibrary) node.href = "/library/" + encodeURIComponent(w.workoutId) + "?from=dashboard";

    var when = el("p", "up-when");
    when.appendChild(el("span", "", whenLabel(w.date)));
    when.appendChild(el("span", "", minutes(w.duration)));
    node.appendChild(when);

    if (w.program) {
      var where = w.week && w.day ? " · Week " + w.week + ", Day " + w.day : "";
      node.appendChild(el("p", "up-program", w.program + where));
    }
    node.appendChild(el("h3", "up-title", w.title || "Workout"));

    var meta = [w.coach, w.level, w.type || (w.custom ? "Custom" : ""), w.targetArea && w.targetArea.toLowerCase()]
      .filter(Boolean).join(" · ");
    if (meta) node.appendChild(el("p", "up-meta", meta));
    if (w.description) node.appendChild(el("p", "up-desc", w.description));

    var moves = w.movements || [];
    if (moves.length) {
      var line = el("p", "up-moves");
      line.appendChild(el("b", "", moves.length + (moves.length === 1 ? " movement: " : " movements: ")));
      var shown = moves.slice(0, MAX_MOVES).join(", ");
      line.appendChild(document.createTextNode(shown + (moves.length > MAX_MOVES ? ", +" + (moves.length - MAX_MOVES) + " more" : "")));
      node.appendChild(line);
    }
    return node;
  }

  fetch("/api/up-next?today=" + isoLocal(new Date()), { credentials: "same-origin" }).then(function (response) {
    return response.ok ? response.json() : null;
  }).then(function (body) {
    var workouts = body && body.workouts || [];
    if (!workouts.length) return;
    grid.replaceChildren.apply(grid, workouts.map(card));
    box.hidden = false;
  }).catch(function () { /* the section just stays hidden */ });
})();

// Plan Workout: a terse readout of a library workout's blocks, movements and sets, with the weight to expect for
// each set from your best 1RM and from your last session (the custom builder's suggested-weight math).
(function () {
  "use strict";

  var H = window.TonalWebHistory, W = window.TonalWebWeightGrid;
  var app = document.getElementById("plan-app");
  var blocksEl = document.getElementById("plan-blocks");
  if (!app || !H || !W || !blocksEl) return;

  var MODE_NAMES = { SF: "Smart Flex", C: "Chains", E: "Eccentric" };
  var els = {
    loading: document.getElementById("plan-loading"),
    error: document.getElementById("plan-error"),
    body: document.getElementById("plan-body"),
    title: document.getElementById("plan-title"),
    made: document.getElementById("plan-made"),
    print: document.getElementById("plan-print")
  };

  function make(tag, className, text) {
    var el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined && text !== null) el.textContent = text;
    return el;
  }

  function cell(tr, content, className) {
    var td = make("td", className);
    if (content instanceof Node) td.appendChild(content); else td.textContent = content;
    tr.appendChild(td);
    return td;
  }

  // { best, last } starting sets for a movement, as in the builder: working sets only, reps per side.
  function liftsOf(movement, history) {
    if (!history || movement.timed || !movement.onMachine) return null;
    var entry = history.byId[movement.movementId];
    if (!entry || !entry.sessions.length) return null;
    return W.sources(H.sessionsOf(entry, history.columns), function (set) {
      return movement.alternating ? Math.round(set.reps / 2) : set.reps;
    });
  }

  function weightFor(source, set) {
    if (!source || !set.reps) return null;
    return Math.round(W.weightAtReps(source.oneRepMax, set.reps, set.mode) * set.pct / 100);
  }

  function setLabel(set, working) {
    if (set.warmUp) return "Warm-up";
    return "Set " + working;
  }

  function repsText(set, movement) {
    if (set.reps) return set.reps + (movement.alternating ? " ea" : "");
    if (set.seconds) return set.seconds + "s";
    return "—";
  }

  function modeTags(set) {
    var frag = document.createDocumentFragment();
    var tags = [];
    if (set.mode) tags.push(MODE_NAMES[set.mode]);
    if (set.dropSet) tags.push("Drop set");
    if (set.burnout) tags.push("Burnout");
    if (set.pct !== 100 && !set.warmUp) tags.push(set.pct + "%");
    if (!tags.length) return document.createTextNode(set.warmUp ? "60%" : "Standard");
    tags.forEach(function (t) { frag.appendChild(make("span", "tag-inline plan-tag", t)); });
    return frag;
  }

  function sourceNote(lifts) {
    if (!lifts || !lifts.best) return null;
    var parts = ["1RM " + H.fmtNumber(lifts.best.oneRepMax, 1) + " (" + H.fmtDate(lifts.best.session.date) + ")"];
    if (lifts.last) parts.push("last " + H.fmtNumber(lifts.last.oneRepMax, 1) + " (" + H.fmtDate(lifts.last.session.date) + ")");
    return parts.join(" · ");
  }

  function render(plan, history) {
    blocksEl.replaceChildren();
    plan.blocks.forEach(function (block, i) {
      var section = make("section", "plan-block");
      section.appendChild(make("h2", "plan-block-title", "Block " + (i + 1)));
      var table = make("table", "data-table plan-table");
      var head = make("tr");
      ["Movement", "Set", "Reps", "Mode", "1RM", "Last"].forEach(function (label, c) {
        head.appendChild(make("th", c >= 4 ? "col-num" : "col-text", label));
      });
      var thead = make("thead"); thead.appendChild(head); table.appendChild(thead);
      var tbody = make("tbody");
      block.movements.forEach(function (movement) {
        var lifts = liftsOf(movement, history);
        var working = 0;
        movement.sets.forEach(function (set, s) {
          if (!set.warmUp) working += 1;
          var tr = make("tr", s === 0 ? "plan-first" : "");
          if (s === 0) {
            var name = make("div", "plan-move");
            var link = make("a", null, movement.name);
            link.href = "/movements/" + encodeURIComponent(movement.movementId);
            name.appendChild(link);
            var note = !movement.onMachine ? "Off the machine" : movement.timed ? "Timed"
              : history === null ? "Loading your history…" : history === false ? "History unavailable"
              : sourceNote(lifts) || "No working sets yet";
            name.appendChild(make("small", "muted plan-source", note));
            var nameCell = cell(tr, name, "plan-move-cell");
            nameCell.rowSpan = movement.sets.length;
          }
          cell(tr, setLabel(set, working));
          cell(tr, repsText(set, movement), "col-text");
          cell(tr, modeTags(set));
          var best = weightFor(lifts && lifts.best, set), last = weightFor(lifts && lifts.last, set);
          cell(tr, best === null ? "—" : String(best), "col-num plan-weight");
          cell(tr, last === null ? "—" : String(last), "col-num plan-weight");
          tbody.appendChild(tr);
        });
      });
      table.appendChild(tbody);
      var wrap = make("div", "table-wrap"); wrap.appendChild(table);
      section.appendChild(wrap);
      blocksEl.appendChild(section);
    });
    var w = plan.workout || {};
    if (w.title) { els.title.textContent = w.title; document.title = w.title + " · Plan · TonalWeb (unofficial)"; }
    els.made.textContent = "Weights in lbs. Planned " + H.fmtDate(new Date().toISOString().slice(0, 10)) +
      (w.duration ? " · about " + Math.round(w.duration / 60) + " minutes" : "") + ".";
  }

  var plan = null, history = null;
  function draw() { if (plan) render(plan, history); }

  fetch("/api/library/" + encodeURIComponent(app.getAttribute("data-workout")), { credentials: "same-origin" })
    .then(function (response) {
      if (response.status === 401) { window.location.href = "/login"; throw new Error("Signed out"); }
      if (response.status === 502) throw new Error("Tonal didn't answer just now, so this workout's sets couldn't be loaded. Try again in a minute.");
      if (!response.ok) throw new Error("This workout couldn't be loaded (" + response.status + ").");
      return response.json();
    }).then(function (result) {
      plan = result;
      if (!plan.blocks.length) throw new Error("Tonal has no sets for this workout.");
      els.body.hidden = false;
      draw();
    }).catch(function (error) {
      els.error.textContent = error.message;
      els.error.hidden = false;
    }).finally(function () { els.loading.hidden = true; });

  H.load(app.getAttribute("data-user"), false, app.getAttribute("data-version")).then(function (data) {
    var byId = {};
    (data.movements || []).forEach(function (m) { byId[m.id] = m; });
    history = { byId: byId, columns: data.sessionColumns };
    draw();
  }, function () { history = false; draw(); });

  if (els.print) els.print.addEventListener("click", function () { window.print(); });
})();

// Custom workout builder: blocks of movements with sets per block, reps (or seconds) per set, warm-up and the
// weight and assistance modes. The draft itself lives in custom-draft.js (this browser's localStorage).
(function () {
  "use strict";

  var C = window.TonalWebCustom;
  var app = document.getElementById("custom-app");
  if (!app || !C) return;

  var REPS = { min: 1, max: 50, step: 1, fallback: 10 };
  var SECONDS = { min: 5, max: 300, step: 5, fallback: 30 };
  var PICKER_PAGE = 60;
  var WEIGHT_MODES = [["flex", "Smart Flex"], ["eccentric", "Eccentric"], ["chains", "Chains"]];
  var ASSIST_MODES = [["spotter", "Spotter"], ["burnout", "Burnout"], ["dropSet", "Drop set"]];

  var els = {
    title: document.getElementById("custom-title"),
    summary: document.getElementById("custom-summary"),
    volume: document.getElementById("custom-volume"),
    blocks: document.getElementById("blocks"),
    addBlock: document.getElementById("add-block"),
    clear: document.getElementById("clear-custom"),
    send: document.getElementById("send-custom"),
    sendNew: document.getElementById("send-new"),
    editingNote: document.getElementById("editing-note"),
    sendHint: document.getElementById("send-hint"),
    sendResult: document.getElementById("send-result"),
    error: document.getElementById("catalog-error"),
    status: document.getElementById("drag-status"),
    pickerList: document.getElementById("picker-list"),
    pickerCount: document.getElementById("picker-count"),
    pickerMore: document.getElementById("picker-more"),
    pickerClear: document.getElementById("p-clear"),
    target: document.getElementById("p-target")
  };
  var filters = {
    q: document.getElementById("p-search"),
    body: document.getElementById("p-body"),
    pp: document.getElementById("p-pushpull"),
    arm: document.getElementById("p-arm"),
    muscle: document.getElementById("p-muscle"),
    acc: document.getElementById("p-accessory")
  };

  var draft = C.load();
  var catalog = null;          // movement id -> catalog record; null until loaded
  var catalogList = [];
  var ready = false;
  var open = {};               // item id -> editor open
  var eachSet = {};            // item id -> per-set list shown
  var fresh = null;            // item id just added, to flash it
  var pickerLimit = PICKER_PAGE;
  var targetBlockId = "";      // "" means the last block
  var sending = false;
  var lastSent = null;         // what was last sent from this page, to warn before sending the same thing twice
  var W = window.TonalWebWeightGrid, H = window.TonalWebHistory;
  var liftHistory = null;         // movement id -> its history entry, once the shared history has loaded
  var historyState = "idle";   // idle, loading, done or failed
  var historyColumns = [];
  var liftCache = {};          // movement id -> { best, last } starting sets for the suggested weights

  // ---- Dialogs: the modes guide and our own confirm (instead of the browser's) ----

  var modesDialog = document.getElementById("modes-dialog");
  var confirmDialog = document.getElementById("confirm-dialog");
  var weightsDialog = document.getElementById("weights-dialog");
  var confirmResolve = null;

  function openModes() { if (!modesDialog.open) modesDialog.showModal(); }

  // Resolves true for OK, false for Cancel, Escape or a click outside. opts.text is a string, or a list of strings,
  // "\n" for a line break and { name: "…" } parts, which show a custom's name in bold accent instead of in quotes.
  function askConfirm(opts) {
    document.getElementById("confirm-title").textContent = opts.title;
    var text = document.getElementById("confirm-text");
    text.replaceChildren();
    [].concat(opts.text).forEach(function (part) {
      if (part === "\n") text.appendChild(document.createElement("br"));
      else text.appendChild(typeof part === "string" ? document.createTextNode(part) : make("strong", "dialog-name", part.name));
    });
    document.getElementById("confirm-ok").textContent = opts.ok || "OK";
    document.getElementById("confirm-cancel").textContent = opts.cancel || "Cancel";
    confirmDialog.classList.toggle("tw-dialog-danger", !!opts.danger);
    confirmDialog.returnValue = "";
    confirmDialog.showModal();
    document.getElementById(opts.danger || opts.focusCancel ? "confirm-cancel" : "confirm-ok").focus();
    return new Promise(function (resolve) { confirmResolve = resolve; });
  }

  confirmDialog.addEventListener("close", function () {
    if (confirmResolve) confirmResolve(confirmDialog.returnValue === "ok");
    confirmResolve = null;
  });

  [modesDialog, confirmDialog, weightsDialog].forEach(function (dialog) {
    dialog.addEventListener("click", function (event) {
      if (event.target.closest("[data-close]")) return dialog.close();
      var r = dialog.getBoundingClientRect();   // a click on the backdrop lands on the dialog itself, outside its box
      if (event.target === dialog && (event.clientX < r.left || event.clientX > r.right ||
          event.clientY < r.top || event.clientY > r.bottom)) dialog.close("cancel");
    });
  });

  document.addEventListener("click", function (event) {
    if (event.target.closest("[data-open-modes]")) openModes();
    if (event.target.closest("[data-open-weights]") && !weightsDialog.open) weightsDialog.showModal();
  });

  // ---- Helpers ----

  function make(tag, className, text) {
    var el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined && text !== null) el.textContent = text;
    return el;
  }

  function button(className, text, action, data, label) {
    var b = make("button", className, text);
    b.type = "button";
    if (action) b.setAttribute("data-action", action);
    Object.keys(data || {}).forEach(function (k) { b.setAttribute("data-" + k, data[k]); });
    if (label) b.setAttribute("aria-label", label);
    return b;
  }

  function movementOf(item) { return (catalog && catalog[item.movementId]) || null; }
  // Timed: a movement Tonal always times (planks), or a lift you chose to do for time at your usual weight.
  function alwaysTimed(item) { var m = movementOf(item); return !!m && m.countReps === false; }
  function isTimed(item) { return alwaysTimed(item) || (!!item.timed && !!movementOf(item)); }
  function scale(item) { return isTimed(item) ? SECONDS : REPS; }
  function clamp(n, s) { return Math.max(s.min, Math.min(s.max, n)); }

  // Every item carries one target per set of its block. Fills in defaults and follows the block's set count.
  function fitTargets(item, sets) {
    var s = scale(item);
    var t = Array.isArray(item.targets) && item.targets.length ? item.targets.slice(0, sets) : [s.fallback];
    while (t.length < sets) t.push(t[t.length - 1]);
    t = t.map(function (n) { return clamp(Math.round(n), s); });
    var changed = !item.targets || t.length !== item.targets.length || t.some(function (n, i) { return n !== item.targets[i]; });
    item.targets = t;
    return changed;
  }

  function findItem(id) {
    for (var b = 0; b < draft.blocks.length; b++) {
      var items = draft.blocks[b].items;
      for (var i = 0; i < items.length; i++) if (items[i].id === id) return { block: b, index: i, item: items[i] };
    }
    return null;
  }

  function unit(item) {
    if (isTimed(item)) return "sec";
    var m = movementOf(item);
    return m && m.isAlternating ? "reps/side" : "reps";
  }

  function targetsText(item) {
    var t = item.targets || [];
    var same = t.every(function (n) { return n === t[0]; });
    return (same ? t.length + " × " + t[0] : t.join(" / ")) + " " + unit(item);
  }

  function dropLastOnly(item) { return !!(item.dropSet && item.dropLast && item.targets && item.targets.length > 1); }

  function modesText(item) {
    var on = WEIGHT_MODES.concat(ASSIST_MODES).filter(function (m) { return item[m[0]]; }).map(function (m) {
      return m[0] === "dropSet" && dropLastOnly(item) ? "Drop set (last set)" : m[1];
    });
    if (item.warmUp) on.unshift("Warm-up");
    return on.join(" · ");
  }

  function commit(announce) {
    draft = C.save(draft);   // C notifies, which re-renders
    if (announce) els.status.textContent = announce;
  }

  // ---- Icons: arm angle, attachment, bench (inline SVG, drawn with the text colour) ----

  var SVG = "http://www.w3.org/2000/svg";
  // Where the arm leaves the column and where its end points: High angles up, Middle straight out, Low down.
  var ARM = { High: [7, 18, 3], Middle: [12, 20, 12], Low: [17, 18, 21] };
  var ACCESSORY_NAMES = { Handles: "Handles", StraightBar: "Smart bar", Rope: "Rope", PilatesLoops: "Pilates loops",
                          AnkleStraps: "Ankle straps" };
  var SHAPES = {
    Handles: [["path", { d: "M12 3 5 13M12 3l7 10" }], ["rect", { x: 3, y: 13, width: 18, height: 6, rx: 3 }]],
    StraightBar: [["path", { d: "M2 14h20M7 14V6M17 14V6" }], ["rect", { x: 2, y: 11.5, width: 3, height: 5, rx: 1, fill: "currentColor" }],
                  ["rect", { x: 19, y: 11.5, width: 3, height: 5, rx: 1, fill: "currentColor" }]],
    Rope: [["path", { d: "M12 2v4M12 6c-1 5-4 8-6 12M12 6c1 5 4 8 6 12" }],
           ["circle", { cx: 6, cy: 19.5, r: 2, fill: "currentColor" }], ["circle", { cx: 18, cy: 19.5, r: 2, fill: "currentColor" }]],
    PilatesLoops: [["path", { d: "M12 2v4" }], ["ellipse", { cx: 12, cy: 13.5, rx: 8, ry: 6.5 }], ["ellipse", { cx: 12, cy: 13.5, rx: 4.5, ry: 3 }]],
    AnkleStraps: [["path", { d: "M12 2v5" }], ["rect", { x: 5, y: 7, width: 14, height: 10, rx: 4 }], ["path", { d: "M5 12h14" }],
                  ["rect", { x: 10, y: 9.5, width: 4, height: 5, rx: 1 }]],
    Bench: [["rect", { x: 2, y: 8, width: 20, height: 4, rx: 1.5, fill: "currentColor" }], ["path", { d: "M6 12v8M18 12v8M3.5 20h5M15.5 20h5" }]]
  };

  function svgIcon(parts, label) {
    var svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("class", "mv-icon");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", label);
    var title = document.createElementNS(SVG, "title");
    title.textContent = label;
    svg.appendChild(title);
    parts.forEach(function (part) {
      var el = document.createElementNS(SVG, part[0]);
      Object.keys(part[1]).forEach(function (k) { el.setAttribute(k, part[1][k]); });
      svg.appendChild(el);
    });
    return svg;
  }

  function armIcon(angle) {
    var a = ARM[angle];
    if (!a) return null;
    return svgIcon([["rect", { x: 3, y: 2, width: 4, height: 20, rx: 1.2 }], ["path", { d: "M7 " + a[0] + "L" + a[1] + " " + a[2] }],
                    ["circle", { cx: a[1], cy: a[2], r: 2, fill: "currentColor" }]], "Arm angle: " + angle);
  }

  function accessoryIcon(accessory) {
    var shape = SHAPES[accessory];
    return shape ? svgIcon(shape, ACCESSORY_NAMES[accessory] || accessory) : null;
  }

  function benchIcon(m) { return m && m.bench ? svgIcon(SHAPES.Bench, "Uses the bench") : null; }

  // Three fixed-width cells, so the icons line up down a block and in the picker.
  function iconCells(m) {
    var cells = [armIcon(m && m.armAngle), accessoryIcon(m && m.accessory), benchIcon(m)];
    var fragment = document.createDocumentFragment();
    cells.forEach(function (icon, i) {
      var cell = make("span", "mv-cell mv-cell-" + ["arm", "acc", "bench"][i]);
      if (icon) cell.appendChild(icon);
      else if (i < 2 && m && m.onMachine === false) cell.title = "Off the machine";
      fragment.appendChild(cell);
    });
    return fragment;
  }

  function disabledModes(item) { var m = movementOf(item); return (m && m.disabledModes) || []; }

  // ---- Suggested weights: Weight to match's math, for each set's reps and weight mode ----

  // The same history every other page uses (shared across tabs), loaded once there's a movement to weigh.
  function loadHistory() {
    if (historyState !== "idle" || !W || !H || !C.count(draft)) return;
    historyState = "loading";
    H.load(app.getAttribute("data-user"), false, app.getAttribute("data-version")).then(function (data) {
      liftHistory = {};
      historyColumns = data.sessionColumns;
      (data.movements || []).forEach(function (m) { liftHistory[m.id] = m; });
      historyState = "done";
    }, function () {
      historyState = "failed";
    }).then(render);
  }

  // The 1RM and Last starting sets, as on the movement page: working sets only, reps per arm when alternating.
  function liftsOf(item) {
    var m = movementOf(item);
    if (!liftHistory || !m || isTimed(item) || m.onMachine === false) return null;
    if (!(item.movementId in liftCache)) {
      var entry = liftHistory[item.movementId];
      var alternating = !!m.isAlternating;
      liftCache[item.movementId] = entry && entry.sessions.length
        ? W.sources(H.sessionsOf(entry, historyColumns), function (set) { return alternating ? Math.round(set.reps / 2) : set.reps; })
        : { best: null, last: null };
    }
    return liftCache[item.movementId];
  }

  function modeCode(item) { return item.flex ? "SF" : item.chains ? "C" : item.eccentric ? "E" : ""; }

  // [{ key, label, sets: [weight per set], warmUp }] for 1RM and Last, or [] when there's nothing to go on.
  function suggestions(item) {
    var lifts = liftsOf(item);
    if (!lifts || !lifts.best) return [];
    var code = modeCode(item);
    return [["best", "1RM"], ["last", "Last"]].filter(function (s) { return lifts[s[0]]; }).map(function (s) {
      var set = lifts[s[0]];
      var sets = item.targets.map(function (reps) { return W.weightAtReps(set.oneRepMax, reps, code); });
      return { key: s[0], label: s[1], set: set, sets: sets, warmUp: Math.round(sets[0] * 0.6) };
    });
  }

  function sourceTitle(s) {
    return (s.key === "best" ? "Your best set ever" : "Your last time") + ": estimated 1RM " + H.fmtNumber(s.set.oneRepMax, 1) +
      " on " + H.fmtDate(s.set.session.date);
  }

  // "1RM 31 / 33 / 35 · Last 26 / 28 / 30 lbs" under the movement's name; one number when every set has the same reps.
  function weightsLine(item) {
    var list = suggestions(item);
    if (!list.length) return null;
    var same = item.targets.every(function (n) { return n === item.targets[0]; });
    var line = make("span", "c-item-weights");
    list.forEach(function (s, i) {
      if (i) line.appendChild(document.createTextNode(" · "));
      var part = make("span", "c-weight");
      part.title = sourceTitle(s);
      part.appendChild(make("span", "c-weight-label", s.label + " "));
      part.appendChild(make("span", "c-weight-value", same ? String(s.sets[0]) : s.sets.join(" / ")));
      line.appendChild(part);
    });
    line.appendChild(document.createTextNode(" lbs"));
    var info = button("info-btn", "i", null, null, "What do these weights mean?");
    info.setAttribute("data-open-weights", "");
    info.title = "What do these weights mean?";
    line.appendChild(info);
    return line;
  }

  // "1RM 31 · Last 26 lbs" for one set (index), or for the warm-up (index "warmUp").
  function weightsFor(list, index) {
    if (!list.length) return null;
    return make("span", "c-weight-set muted small", list.map(function (s) {
      return s.label + " " + (index === "warmUp" ? s.warmUp : s.sets[index]);
    }).join(" · ") + " lbs");
  }

  function noWeightsNote(item) {
    var m = movementOf(item);
    if (!m || isTimed(item) || m.onMachine === false) return null;
    if (historyState === "loading" || historyState === "idle") return "Loading your history for suggested weights…";
    if (historyState === "failed") return "Couldn't load your history, so there are no suggested weights just now.";
    return "No working sets of this movement yet, so there's no suggested weight.";
  }

  // ---- Rendering ----

  function stepper(label, value, decAction, incAction, data, s, valueText) {
    var wrap = make("div", "stepper");
    wrap.setAttribute("role", "group");
    wrap.setAttribute("aria-label", label);
    var dec = button("stepper-btn", "−", decAction, data, "Less");
    var inc = button("stepper-btn", "+", incAction, data, "More");
    if (s && typeof value === "number") { dec.disabled = value <= s.min; inc.disabled = value >= s.max; }
    dec.setAttribute("data-key", decAction + ":" + JSON.stringify(data));
    inc.setAttribute("data-key", incAction + ":" + JSON.stringify(data));
    wrap.appendChild(dec);
    wrap.appendChild(make("output", "stepper-value", valueText || String(value)));
    wrap.appendChild(inc);
    return wrap;
  }

  function modeButtons(item, modes) {
    var off = disabledModes(item);
    var row = make("div", "mode-row");
    modes.forEach(function (m) {
      var b = button("mode-btn", m[1], "mode", { item: item.id, mode: m[0] });
      b.setAttribute("aria-pressed", item[m[0]] ? "true" : "false");
      b.setAttribute("data-key", "mode:" + item.id + ":" + m[0]);
      if (off.indexOf(m[0]) >= 0) { b.disabled = true; b.title = "Tonal doesn't offer " + m[1] + " for this movement"; }
      row.appendChild(b);
    });
    return row;
  }

  function editor(item) {
    var s = scale(item), m = movementOf(item), timed = isTimed(item);
    var weights = suggestions(item);
    var box = make("div", "c-edit");
    box.id = "edit-" + item.id;

    var type = make("div", "c-edit-row");
    type.appendChild(make("span", "c-edit-label", "Set type"));
    if (alwaysTimed(item) || !m) {
      type.appendChild(make("span", "c-edit-text", timed ? "Duration (timed movement)" : "Reps"));
    } else {
      // A lift can run for reps or for time (at your usual weight), as Tonal's own workouts often do.
      var seg = make("div", "seg");
      seg.setAttribute("role", "group");
      seg.setAttribute("aria-label", "Set type");
      [[false, m.isAlternating ? "Reps per side" : "Reps"], [true, "Seconds"]].forEach(function (opt) {
        var b = button("seg-btn", opt[1], "timed", { item: item.id });
        b.setAttribute("data-timed", opt[0] ? "1" : "0");
        b.setAttribute("aria-pressed", String(timed === opt[0]));
        b.setAttribute("data-key", "timed:" + item.id + ":" + (opt[0] ? 1 : 0));
        seg.appendChild(b);
      });
      type.appendChild(seg);
      if (timed) type.appendChild(make("span", "muted small", "for time, at your usual weight"));
    }
    box.appendChild(type);

    var all = make("div", "c-edit-row");
    all.appendChild(make("span", "c-edit-label", "All sets"));
    var t = item.targets;
    var same = t.every(function (n) { return n === t[0]; });
    all.appendChild(stepper("All sets", same ? t[0] : null, "all-dec", "all-inc", { item: item.id }, same ? s : null,
      same ? t[0] + " " + unit(item) : "Mixed"));
    if (same && weights.length) all.appendChild(weightsFor(weights, 0));
    var toggle = button("link-btn", eachSet[item.id] ? "Hide each set ▴" : "Each set ▾", "each", { item: item.id });
    toggle.setAttribute("aria-expanded", eachSet[item.id] ? "true" : "false");
    toggle.setAttribute("data-key", "each:" + item.id);
    all.appendChild(toggle);
    box.appendChild(all);

    if (eachSet[item.id]) {
      var list = make("ol", "c-sets");
      t.forEach(function (n, i) {
        var li = make("li", "c-edit-row");
        li.appendChild(make("span", "c-edit-label", "Set " + (i + 1)));
        li.appendChild(stepper("Set " + (i + 1), n, "set-dec", "set-inc", { item: item.id, set: i }, s, n + " " + unit(item)));
        if (weights.length) li.appendChild(weightsFor(weights, i));
        list.appendChild(li);
      });
      box.appendChild(list);
    }

    var warm = make("label", "c-edit-row c-check");
    var check = make("input");
    check.type = "checkbox";
    check.checked = item.warmUp;
    check.setAttribute("data-action", "warmup");
    check.setAttribute("data-item", item.id);
    check.setAttribute("data-key", "warmup:" + item.id);
    warm.appendChild(check);
    warm.appendChild(make("span", "", "Add a warm-up set"));
    if (item.warmUp && weights.length) warm.appendChild(weightsFor(weights, "warmUp"));
    box.appendChild(warm);
    if (!weights.length) {
      var why = noWeightsNote(item);
      if (why) box.appendChild(make("p", "muted small", why));
    }

    var modesHead = make("h4", "c-edit-head", "Weight modes (only one active at a time)");
    var explain = button("link-btn", "What do these do?", null, null);
    explain.setAttribute("data-open-modes", "");
    modesHead.appendChild(explain);
    box.appendChild(modesHead);
    box.appendChild(modeButtons(item, WEIGHT_MODES));
    box.appendChild(make("h4", "c-edit-head", "Assistance modes"));
    box.appendChild(modeButtons(item, ASSIST_MODES));
    if (item.dropSet && t.length > 1) {
      var last = make("label", "c-edit-row c-check");
      var lastCheck = make("input");
      lastCheck.type = "checkbox";
      lastCheck.checked = !!item.dropLast;
      lastCheck.setAttribute("data-action", "droplast");
      lastCheck.setAttribute("data-item", item.id);
      lastCheck.setAttribute("data-key", "droplast:" + item.id);
      last.appendChild(lastCheck);
      last.appendChild(make("span", "", "Only the last set is a drop set (set" + (t.length > 2 ? "s 1–" + (t.length - 1) : " 1") +
        " regular, then set " + t.length + " drops)"));
      box.appendChild(last);
      if (item.dropLast && item.spotter) {
        box.appendChild(make("p", "muted small", "Spotter stays on for the regular sets and is off for the drop set, " +
          "as in Tonal's own drop-set workouts."));
      }
    }
    var off = disabledModes(item);
    if (off.length === WEIGHT_MODES.length + ASSIST_MODES.length) box.appendChild(make("p", "muted small", "Tonal doesn't offer weight or assistance modes for this movement."));
    else if (off.length) box.appendChild(make("p", "muted small", "Greyed-out modes aren't offered for this movement on Tonal."));
    return box;
  }

  function itemRow(item) {
    var li = make("li", "c-item" + (open[item.id] ? " is-open" : "") + (fresh === item.id ? " is-new" : ""));
    li.setAttribute("data-item-id", item.id);
    var row = make("div", "c-item-row");

    var handle = button("drag-handle", "⠿", null, null, "Move " + item.name + ". Drag, or use the arrow keys.");
    handle.setAttribute("data-key", "handle:" + item.id);
    row.appendChild(handle);

    var toggle = button("c-item-toggle", null, "toggle", { item: item.id });
    toggle.setAttribute("aria-expanded", open[item.id] ? "true" : "false");
    toggle.setAttribute("aria-controls", "edit-" + item.id);
    toggle.setAttribute("data-key", "toggle:" + item.id);
    toggle.appendChild(make("span", "c-item-name", item.name));
    var sum = make("span", "c-item-sum", targetsText(item));
    var modes = modesText(item);
    if (modes) sum.appendChild(make("span", "c-item-modes", " · " + modes));
    toggle.appendChild(sum);
    toggle.appendChild(make("span", "c-item-edit-hint", open[item.id] ? "Done ▴" : "Edit ▾"));
    // The weights sit under the toggle, not inside it, so their info button can be clicked on its own.
    var main = make("div", "c-item-main");
    main.appendChild(toggle);
    var weights = weightsLine(item);
    if (weights) main.appendChild(weights);
    row.appendChild(main);
    row.appendChild(iconCells(movementOf(item)));

    var link = make("a", "c-item-link", "↗");
    link.href = "/movements/" + encodeURIComponent(item.movementId);
    link.setAttribute("aria-label", "Open " + item.name + "'s page");
    link.title = "Open the movement page";
    row.appendChild(link);
    row.appendChild(button("c-item-remove", "×", "remove", { item: item.id }, "Remove " + item.name));
    li.appendChild(row);
    if (open[item.id]) li.appendChild(editor(item));
    return li;
  }

  function blockCard(block, index) {
    var card = make("section", "c-block");
    card.setAttribute("data-block-id", block.id);
    card.setAttribute("aria-label", "Block " + (index + 1));

    var head = make("header", "c-block-head");
    head.appendChild(make("h2", "c-block-title", "Block " + (index + 1)));
    var tools = make("div", "c-block-tools");
    var up = button("icon-btn", "↑", "block-up", { block: index }, "Move block " + (index + 1) + " up");
    up.disabled = index === 0;
    var down = button("icon-btn", "↓", "block-down", { block: index }, "Move block " + (index + 1) + " down");
    down.disabled = index === draft.blocks.length - 1;
    tools.appendChild(up);
    tools.appendChild(down);
    tools.appendChild(button("icon-btn", "×", "block-delete", { block: index }, "Delete block " + (index + 1)));
    head.appendChild(tools);
    card.appendChild(head);

    var sets = make("div", "c-block-sets");
    sets.appendChild(make("span", "c-edit-label", "Sets in this block"));
    sets.appendChild(stepper("Sets in block " + (index + 1), block.sets, "sets-dec", "sets-inc", { block: index },
      { min: 1, max: C.MAX_SETS }));
    card.appendChild(sets);

    if (block.items.length) {
      var cols = make("div", "c-item-row c-cols");
      cols.setAttribute("aria-hidden", "true");
      cols.appendChild(make("span"));
      cols.appendChild(make("span"));
      ["Arm", "Attach", "Bench"].forEach(function (t) { cols.appendChild(make("span", "mv-cell", t)); });
      card.appendChild(cols);
    }
    var list = make("ul", "c-items");
    block.items.forEach(function (item) { list.appendChild(itemRow(item)); });
    card.appendChild(list);
    if (!block.items.length) card.appendChild(make("p", "c-empty muted", "Empty block. Drag a movement here or add one below."));
    return card;
  }

  function render() {
    if (!ready) return;
    var fixed = false;
    draft.blocks.forEach(function (b) {
      b.items.forEach(function (it) {
        if (fitTargets(it, b.sets)) fixed = true;
        disabledModes(it).forEach(function (mode) { if (it[mode]) { it[mode] = false; fixed = true; } });
      });
    });
    if (fixed && catalog) { draft = C.save(draft); return; }  // saving re-renders

    var focusKey = document.activeElement && document.activeElement.getAttribute("data-key");
    var fragment = document.createDocumentFragment();
    draft.blocks.forEach(function (b, i) { fragment.appendChild(blockCard(b, i)); });
    els.blocks.replaceChildren(fragment);
    if (focusKey) {
      var again = els.blocks.querySelector('[data-key="' + focusKey.replace(/"/g, '\\"') + '"]');
      if (again) again.focus();
    }
    fresh = null;

    if (document.activeElement !== els.title) els.title.value = draft.title;
    var moves = C.count(draft);
    var totalSets = draft.blocks.reduce(function (n, b) {
      return n + b.items.reduce(function (m, it) { return m + b.sets + (it.warmUp ? 1 : 0); }, 0);
    }, 0);
    els.summary.textContent = moves
      ? moves + " movement" + (moves === 1 ? "" : "s") + " · " + draft.blocks.length + " block" +
        (draft.blocks.length === 1 ? "" : "s") + " · " + totalSets + " sets in all"
      : "No movements yet. Add some below, or with the + next to any movement on Tonal Planner.";
    renderVolume();
    renderTargets();
    renderSend();
  }

  // The whole custom's projected volume at the suggested weights; nothing until the history is in.
  function renderVolume() {
    var P = window.TonalWebProjectedVolume;
    if (!els.volume || !P) return;
    var text = null;
    if (liftHistory && catalog) {
      var moves = [];
      draft.blocks.forEach(function (b) {
        b.items.forEach(function (it) {
          var m = movementOf(it), timed = isTimed(it), mode = modeCode(it);
          var sets = it.targets.map(function (n) { return { reps: timed ? null : n, seconds: timed ? n : null, mode: mode, pct: 100 }; });
          if (it.warmUp) sets.unshift(Object.assign({}, sets[0], { pct: 60 }));
          moves.push({ movementId: it.movementId, alternating: !!(m && m.isAlternating), sets: sets });
        });
      });
      text = P.describe(P.project(moves, { byId: liftHistory, columns: historyColumns }));
    }
    els.volume.replaceChildren.apply(els.volume, text ? [P.element(text, "pv-heading")] : []);
  }

  // ---- Sending to Tonal ----

  function currentTitle() { return els.title.value.replace(/\s+/g, " ").trim(); }

  function sendBlocker() {
    if (!catalog) return "Waiting for Tonal's movement library.";
    if (!C.count(draft)) return "Add a movement to send this custom to Tonal.";
    if (!currentTitle()) return "Name your custom to send it to Tonal.";
    return "";
  }

  function renderSend() {
    var why = sending ? "Sending…" : sendBlocker();
    var editing = draft.editing;
    els.send.disabled = sending || !!why;
    els.send.textContent = sending ? "Saving…" : editing ? "Save changes" : "Send to Tonal";
    if (els.sendNew) {
      els.sendNew.hidden = !editing;
      els.sendNew.disabled = sending || !!why;
    }
    if (els.editingNote) {
      els.editingNote.hidden = !editing;
      els.editingNote.textContent = editing ? "Editing your custom \u201c" + editing.title + "\u201d. Save changes " +
        "replaces it on Tonal; Save as new custom keeps it and adds this as another." : "";
    }
    els.sendHint.textContent = why === "Sending…" ? "" : why;
    if (currentTitle()) els.title.removeAttribute("aria-invalid");
  }

  function showResult(kind, text, note) {
    els.sendResult.className = "alert " + (kind === "ok" ? "alert-ok" : "alert-error");
    els.sendResult.replaceChildren();
    [].concat(text).forEach(function (part) {
      els.sendResult.appendChild(typeof part === "string" ? document.createTextNode(part) : make("strong", "dialog-name", part.name));
    });
    if (note) els.sendResult.appendChild(make("span", "alert-note", note));
    els.sendResult.hidden = false;
  }

  function payload(replaceId) {
    return {
      title: currentTitle(),
      replaceId: replaceId || undefined,
      blocks: draft.blocks.map(function (b) {
        return {
          sets: b.sets,
          items: b.items.map(function (it) {
            return { movementId: it.movementId, name: it.name, targets: it.targets, warmUp: !!it.warmUp,
                     flex: !!it.flex, eccentric: !!it.eccentric, chains: !!it.chains, spotter: !!it.spotter,
                     burnout: !!it.burnout, dropSet: !!it.dropSet, dropLast: !!it.dropLast, timed: !!it.timed };
          })
        };
      })
    };
  }

  // Send: a new custom on Tonal, or (when editing one of yours) "Save changes" over it, which asks first because it
  // can't be undone.
  function startSend(replace) {
    if (sending) return;
    var title = currentTitle();
    if (!title) {
      els.title.setAttribute("aria-invalid", "true");
      els.title.focus();
      return renderSend();
    }
    if (sendBlocker()) return renderSend();
    draft.title = els.title.value;   // don't lose a name typed in the last 250 ms
    var editing = replace ? draft.editing : null;
    if (editing) {
      var replaceBody = JSON.stringify(payload(editing.id));
      return askConfirm({
        title: "Replace it on Tonal?",
        text: ["Your custom ", { name: editing.title }, " on Tonal will be replaced by this version" +
               (title !== editing.title ? ", named " : "."), title !== editing.title ? { name: title } : "",
               title !== editing.title ? "." : "", "\n",
               "It keeps its place on your calendar. This can't be undone."],
        ok: "Save changes", danger: true
      }).then(function (yes) { if (yes) send(replaceBody); });
    }
    var body = JSON.stringify(payload());
    var again = lastSent === body;
    askConfirm({
      title: again ? "Send it again?" : draft.editing ? "Save as a new custom?" : "Send to Tonal?",
      text: again
        ? ["You already sent this exact custom. Sending ", { name: title }, " again makes a second copy on Tonal."]
        : [{ name: title }, " will be saved to your Custom Workouts on Tonal" +
           (draft.editing ? ", next to the one you started from." : ".")],
      ok: again ? "Send a copy" : draft.editing ? "Save as new" : "Send to Tonal"
    }).then(function (yes) { if (yes) send(body); });
  }

  els.send.addEventListener("click", function () { startSend(true); });
  if (els.sendNew) els.sendNew.addEventListener("click", function () { startSend(false); });

  function send(body) {
    if (sending) return;
    sending = true;
    els.sendResult.hidden = true;
    renderSend();
    fetch("/api/custom/send", { method: "POST", credentials: "same-origin",
                                 headers: { "Content-Type": "application/json", Accept: "application/json" }, body: body })
      .then(function (response) {
        if (response.status === 401) { window.location.href = "/login"; throw new Error("Your session ended."); }
        return response.json().catch(function () { return {}; }).then(function (data) {
          if (!response.ok) {
            var message = data.message || "Something went wrong. Nothing was sent; try again in a minute.";
            if (data.detail) message += " Tonal said: " + data.detail;
            throw new Error(message);
          }
          return data;
        });
      })
      .then(function (data) {
        lastSent = body;
        if (data.updated) {
          // Saved over your custom: anywhere it's already on your calendar keeps it; offer another day too.
          draft.editing = { id: data.id, title: data.title };
          commit();
          showResult("ok", ["Saved changes to ", { name: data.title }, " on Tonal (" + data.sets + " sets)."],
            "You may need to refresh the Tonal app to see them.");
          var Su = window.TonalWebSchedule;
          var again = Su ? Su.ask({ workoutId: data.id, title: data.title, updated: true }) : Promise.resolve(null);
          return again.then(function (day) {
            if (day) {
              showResult("ok", ["Saved changes to ", { name: data.title }, " and put it on your calendar for " +
                Su.dayLabel(day) + "."], "You may need to refresh the Tonal app to see them.");
            }
            return askConfirm({
            title: "Start a new custom?",
            text: ["Start a new custom, or keep ", { name: data.title }, " here to change it again?"],
            ok: "Start a new custom", cancel: "Keep editing", focusCancel: true
            });
          }).then(function (fresh) { if (fresh) startOver("Started a new custom."); });
        }
        if (draft.editing) { delete draft.editing; commit(); }   // the copy is a custom of its own now
        showResult("ok", ["Sent ", { name: data.title }, " to Tonal (" + data.sets + " sets). " +
          "Find it in your Custom Workouts on Tonal."],
          "You may need to refresh the Tonal app for it to appear.");
        // Offer to put it on the calendar (one click on a day, or close), then a clean slate; keeping the custom
        // (to tweak and send again) is the default.
        var S = window.TonalWebSchedule;
        var scheduled = data.id && S ? S.ask({ workoutId: data.id, title: data.title, sent: true }) : Promise.resolve(null);
        return scheduled.then(function (day) {
          if (day) {
            showResult("ok", ["Sent ", { name: data.title }, " to Tonal and put it on your calendar for " + S.dayLabel(day) + "."],
              "You may need to refresh the Tonal app for it to appear.");
          }
          return askConfirm({
            title: data.id ? "Start a new custom?" : "Sent to Tonal",
            text: data.id
              ? ["Start a new custom, or keep ", { name: data.title }, " to change it and send it again?"]
              : [{ name: data.title }, " is in your Custom Workouts on Tonal.", "\n",
                 "Start a new custom, or keep this one to change it and send it again?"],
            ok: "Start a new custom", cancel: "Keep editing", focusCancel: true
          });
        }).then(function (fresh) { if (fresh) startOver("Started a new custom."); });
      })
      .catch(function (error) { showResult("error", error.message); })
      .finally(function () { sending = false; renderSend(); });
  }

  // ---- Block and item actions ----

  function act(action, el) {
    var data = { block: Number(el.getAttribute("data-block")), item: el.getAttribute("data-item") };
    var found = data.item ? findItem(data.item) : null;
    var block = draft.blocks[data.block];
    var item = found && found.item;
    switch (action) {
      case "sets-dec":
      case "sets-inc":
        block.sets = C.clampSets(block.sets + (action === "sets-inc" ? 1 : -1));
        block.items.forEach(function (it) { fitTargets(it, block.sets); });
        return commit();
      case "block-up":
      case "block-down": {
        var to = data.block + (action === "block-up" ? -1 : 1);
        if (to < 0 || to >= draft.blocks.length) return;
        draft.blocks.splice(to, 0, draft.blocks.splice(data.block, 1)[0]);
        return commit("Block moved to position " + (to + 1) + ".");
      }
      case "block-delete": {
        var removeBlock = function () {
          var at = draft.blocks.indexOf(block);
          if (at < 0) return;
          draft.blocks.splice(at, 1);
          if (!draft.blocks.length) draft.blocks.push(C.newBlock());
          commit("Block deleted.");
        };
        if (!block.items.length) return removeBlock();
        return askConfirm({
          title: "Delete Block " + (data.block + 1) + "?",
          text: "Its " + block.items.length + " movement" + (block.items.length === 1 ? "" : "s") + " will be removed too.",
          ok: "Delete block", danger: true
        }).then(function (yes) { if (yes) removeBlock(); });
      }
      case "toggle":
        open[item.id] = !open[item.id];
        return render();
      case "each":
        eachSet[item.id] = !eachSet[item.id];
        return render();
      case "timed": {
        var wantTimed = el.getAttribute("data-timed") === "1";
        if (!!item.timed === wantTimed) return;
        item.timed = wantTimed;
        // Reps and seconds don't convert: start the sets from the usual default for the new kind.
        item.targets = item.targets.map(function () { return scale(item).fallback; });
        return commit(wantTimed ? item.name + " now runs for time." : item.name + " now counts reps.");
      }
      case "remove":
        draft.blocks[found.block].items.splice(found.index, 1);
        return commit(item.name + " removed.");
      case "all-dec":
      case "all-inc": {
        var s = scale(item), step = action === "all-inc" ? s.step : -s.step;
        item.targets = item.targets.map(function (n) { return clamp(n + step, s); });
        return commit();
      }
      case "set-dec":
      case "set-inc": {
        var sc = scale(item), i = Number(el.getAttribute("data-set"));
        item.targets[i] = clamp(item.targets[i] + (action === "set-inc" ? sc.step : -sc.step), sc);
        return commit();
      }
      case "mode": {
        var mode = el.getAttribute("data-mode");
        var turnOn = !item[mode];
        // Tonal allows one weight mode at a time: picking one turns the others off.
        if (turnOn && WEIGHT_MODES.some(function (m) { return m[0] === mode; })) {
          WEIGHT_MODES.forEach(function (m) { item[m[0]] = false; });
        }
        item[mode] = turnOn;
        if (mode === "dropSet" && turnOn) item.dropLast = true;   // the usual pattern: regular sets, then the drop
        return commit();
      }
    }
  }

  els.blocks.addEventListener("click", function (event) {
    var el = event.target.closest("[data-action]");
    if (el && el.tagName === "BUTTON") act(el.getAttribute("data-action"), el);
  });
  els.blocks.addEventListener("change", function (event) {
    var el = event.target;
    var action = el.getAttribute("data-action");
    if (action !== "warmup" && action !== "droplast") return;
    var found = findItem(el.getAttribute("data-item"));
    if (!found) return;
    if (action === "warmup") found.item.warmUp = el.checked;
    else found.item.dropLast = el.checked;
    commit();
  });

  els.addBlock.addEventListener("click", function () {
    draft.blocks.push(C.newBlock(draft.blocks[draft.blocks.length - 1].sets));
    commit("Block " + draft.blocks.length + " added.");
  });
  function startOver(announce) {
    clearTimeout(titleTimer);
    draft = { title: "", blocks: [C.newBlock()] };
    open = {};
    eachSet = {};
    lastSent = null;
    els.title.value = "";
    commit(announce);
  }

  els.clear.addEventListener("click", function () {
    if (!C.count(draft)) return startOver("Started over.");
    askConfirm({ title: "Start over?", text: "This clears every block and movement in this custom. It can't be undone.",
                 ok: "Start over", danger: true }).then(function (yes) { if (yes) startOver("Started over."); });
  });
  var titleTimer = null;
  els.title.addEventListener("input", function () {
    renderSend();
    clearTimeout(titleTimer);
    titleTimer = setTimeout(function () { draft.title = els.title.value; commit(); }, 250);
  });

  // ---- Moving items: drag with mouse or touch, or arrow keys on the handle ----

  function placeFromDom() {
    var byId = {};
    draft.blocks.forEach(function (b) { b.items.forEach(function (it) { byId[it.id] = it; }); });
    var order = {};
    els.blocks.querySelectorAll(".c-block").forEach(function (card) {
      order[card.getAttribute("data-block-id")] = Array.prototype.map.call(card.querySelectorAll(".c-item"), function (li) {
        return byId[li.getAttribute("data-item-id")];
      }).filter(Boolean);
    });
    draft.blocks.forEach(function (b) {
      b.items = order[b.id] || [];
      b.items.forEach(function (it) { fitTargets(it, b.sets); });
    });
  }

  function describePlace(id) {
    var f = findItem(id);
    return f ? f.item.name + ": Block " + (f.block + 1) + ", position " + (f.index + 1) + "." : "";
  }

  var drag = null;

  els.blocks.addEventListener("pointerdown", function (event) {
    var handle = event.target.closest(".drag-handle");
    if (!handle || event.button !== 0) return;
    var li = handle.closest(".c-item");
    drag = { li: li, handle: handle, id: li.getAttribute("data-item-id"), startX: event.clientX, startY: event.clientY,
             started: false, y: event.clientY, timer: null };
    handle.setPointerCapture(event.pointerId);
  });

  els.blocks.addEventListener("pointermove", function (event) {
    if (!drag) return;
    drag.y = event.clientY;
    if (!drag.started) {
      if (Math.abs(event.clientX - drag.startX) + Math.abs(event.clientY - drag.startY) < 5) return;
      startDrag(event);
    }
    drag.ghost.style.transform = "translate(" + (event.clientX - drag.dx) + "px," + (event.clientY - drag.dy) + "px)";
    placeAt(event.clientX, event.clientY);
  });

  function startDrag(event) {
    var rect = drag.li.getBoundingClientRect();
    drag.started = true;
    drag.dx = event.clientX - rect.left;
    drag.dy = event.clientY - rect.top;
    drag.ghost = drag.li.cloneNode(true);
    drag.ghost.classList.add("c-ghost");
    drag.ghost.style.width = rect.width + "px";
    document.body.appendChild(drag.ghost);
    drag.li.classList.add("is-placeholder");
    app.classList.add("is-dragging");
    drag.timer = window.setInterval(function () {  // scroll while held near the top or bottom edge
      var edge = 70;
      if (drag.y < edge) window.scrollBy(0, -Math.ceil((edge - drag.y) / 4));
      else if (drag.y > window.innerHeight - edge) window.scrollBy(0, Math.ceil((drag.y - window.innerHeight + edge) / 4));
    }, 16);
  }

  function placeAt(x, y) {
    var under = document.elementFromPoint(x, y);
    var card = under && under.closest(".c-block");
    if (!card) return;
    var list = card.querySelector(".c-items");
    var others = Array.prototype.filter.call(list.children, function (el) { return el !== drag.li; });
    var before = null;
    for (var i = 0; i < others.length; i++) {
      var r = others[i].getBoundingClientRect();
      if (y < r.top + r.height / 2) { before = others[i]; break; }
    }
    if (drag.li.parentNode !== list || drag.li.nextSibling !== before) list.insertBefore(drag.li, before);
  }

  function endDrag(cancelled) {
    if (!drag) return;
    var d = drag;
    drag = null;
    if (!d.started) return;
    window.clearInterval(d.timer);
    d.ghost.remove();
    app.classList.remove("is-dragging");
    if (cancelled) { render(); return; }
    placeFromDom();
    commit(describePlace(d.id));
    var handle = els.blocks.querySelector('[data-key="handle:' + d.id + '"]');
    if (handle) handle.focus();
  }

  els.blocks.addEventListener("pointerup", function () { endDrag(false); });
  els.blocks.addEventListener("pointercancel", function () { endDrag(true); });

  els.blocks.addEventListener("keydown", function (event) {
    var handle = event.target.closest(".drag-handle");
    if (!handle || (event.key !== "ArrowUp" && event.key !== "ArrowDown")) return;
    event.preventDefault();
    var f = findItem(handle.closest(".c-item").getAttribute("data-item-id"));
    var items = draft.blocks[f.block].items;
    items.splice(f.index, 1);
    if (event.key === "ArrowUp") {
      if (f.index > 0) items.splice(f.index - 1, 0, f.item);
      else if (f.block > 0) draft.blocks[f.block - 1].items.push(f.item);
      else items.unshift(f.item);
    } else {
      if (f.index < items.length) items.splice(f.index + 1, 0, f.item);
      else if (f.block < draft.blocks.length - 1) draft.blocks[f.block + 1].items.unshift(f.item);
      else items.push(f.item);
    }
    draft.blocks.forEach(function (b) { b.items.forEach(function (it) { fitTargets(it, b.sets); }); });
    commit(describePlace(f.item.id));
  });

  // ---- Movement picker ----

  function fillSelect(select, values) {
    values.forEach(function (value) {
      var option = make("option", "", value);
      option.value = value;
      select.appendChild(option);
    });
  }

  function uniqueSorted(list) {
    var seen = {};
    list.forEach(function (v) { if (v) seen[v] = true; });
    return Object.keys(seen).sort(function (a, b) { return a.localeCompare(b); });
  }

  function renderTargets() {
    var current = els.target.value;
    els.target.replaceChildren();
    draft.blocks.forEach(function (b, i) {
      var option = make("option", "", "Block " + (i + 1) + (i === draft.blocks.length - 1 ? " (last)" : ""));
      option.value = b.id;
      els.target.appendChild(option);
    });
    var keep = targetBlockId && draft.blocks.some(function (b) { return b.id === targetBlockId; });
    els.target.value = keep ? targetBlockId : draft.blocks[draft.blocks.length - 1].id;
    if (!keep && current) targetBlockId = "";
  }

  els.target.addEventListener("change", function () {
    var last = draft.blocks[draft.blocks.length - 1].id;
    targetBlockId = els.target.value === last ? "" : els.target.value;
  });

  function matches(m) {
    if (filters.body.value && m.bodyRegion !== filters.body.value) return false;
    if (filters.pp.value && m.pushPull !== filters.pp.value) return false;
    if (filters.arm.value && m.armAngle !== filters.arm.value) return false;
    if (filters.acc.value && m.accessory !== filters.acc.value) return false;
    if (filters.muscle.value && m.muscleGroups.indexOf(filters.muscle.value) < 0) return false;
    var q = filters.q.value.trim().toLowerCase();
    if (q) {
      var haystack = [m.name, m.bodyRegion, m.pushPull, m.family, m.accessory, m.muscleGroups.join(" ")].join(" ").toLowerCase();
      if (q.split(/\s+/).some(function (w) { return haystack.indexOf(w) < 0; })) return false;
    }
    return true;
  }

  function renderPicker() {
    var rows = catalogList.filter(matches);
    var fragment = document.createDocumentFragment();
    rows.slice(0, pickerLimit).forEach(function (m) {
      var li = make("li", "picker-row");
      var add = button("picker-add", "+", null, { id: m.id, name: m.name }, "Add " + m.name);
      li.appendChild(add);
      var text = make("div", "picker-text");
      var a = make("a", "", m.name);
      a.href = "/movements/" + encodeURIComponent(m.id);
      text.appendChild(a);
      var tags = [m.bodyRegion, m.pushPull, m.countReps ? "" : "Timed", m.isAlternating ? "Alternating" : ""];
      text.appendChild(make("span", "muted small", tags.filter(Boolean).join(" · ")));
      li.appendChild(text);
      var icons = make("span", "picker-icons");
      icons.appendChild(iconCells(m));
      li.appendChild(icons);
      fragment.appendChild(li);
    });
    els.pickerList.replaceChildren(fragment);
    els.pickerCount.textContent = rows.length + " of " + catalogList.length + " movements";
    els.pickerMore.hidden = rows.length <= pickerLimit;
    els.pickerMore.textContent = "Show more (" + Math.max(0, rows.length - pickerLimit) + " left)";
  }

  els.pickerList.addEventListener("click", function (event) {
    var add = event.target.closest(".picker-add");
    if (!add) return;
    var index = draft.blocks.length - 1;
    draft.blocks.forEach(function (b, i) { if (b.id === els.target.value) index = i; });
    var before = C.count(draft);
    C.add(add.getAttribute("data-id"), add.getAttribute("data-name"), index);
    var items = draft.blocks[index].items;
    if (C.count(draft) > before && items.length) fresh = items[items.length - 1].id;
    render();
    els.status.textContent = add.getAttribute("data-name") + " added to Block " + (index + 1) + ".";
    add.classList.remove("just-added");
    void add.offsetWidth;
    add.classList.add("just-added");
  });

  var searchTimer = null;
  filters.q.addEventListener("input", function () {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(function () { pickerLimit = PICKER_PAGE; renderPicker(); }, 120);
  });
  Object.keys(filters).forEach(function (name) {
    if (name !== "q") filters[name].addEventListener("change", function () { pickerLimit = PICKER_PAGE; renderPicker(); });
  });
  els.pickerClear.addEventListener("click", function () {
    Object.keys(filters).forEach(function (name) { filters[name].value = ""; });
    pickerLimit = PICKER_PAGE;
    renderPicker();
  });
  els.pickerMore.addEventListener("click", function () { pickerLimit += PICKER_PAGE * 2; renderPicker(); });

  // ---- Start ----

  C.onChange(function (d) {
    draft = d;
    if (!drag) render();
    loadHistory();
  });

  fetch("/api/movement-catalog", { credentials: "same-origin", headers: { Accept: "application/json" } })
    .then(function (response) {
      if (response.status === 401) { window.location.href = "/login"; throw new Error("Your session ended."); }
      if (!response.ok) throw new Error("We couldn't load Tonal's movement library just now. Your custom is safe; try again in a minute.");
      return response.json();
    })
    .then(function (data) {
      catalogList = data.movements || [];
      catalog = {};
      catalogList.forEach(function (m) { catalog[m.id] = m; });
      fillSelect(filters.body, uniqueSorted(catalogList.map(function (m) { return m.bodyRegion; })));
      fillSelect(filters.pp, uniqueSorted(catalogList.map(function (m) { return m.pushPull; })));
      fillSelect(filters.arm, uniqueSorted(catalogList.map(function (m) { return m.armAngle; })));
      fillSelect(filters.acc, uniqueSorted(catalogList.map(function (m) { return m.accessory; })));
      fillSelect(filters.muscle, uniqueSorted([].concat.apply([], catalogList.map(function (m) { return m.muscleGroups; }))));
      renderPicker();
    })
    .catch(function (error) {
      els.error.textContent = error.message;
      els.error.hidden = false;
    })
    .finally(function () {
      ready = true;
      render();
      loadHistory();
    });
  // Copied in from a plan page (Edit): say so once, with anything that changed on the way in.
  (function showNotice() {
    var box = document.getElementById("custom-notice");
    var raw = null;
    try { raw = window.sessionStorage.getItem("tw-custom-notice"); window.sessionStorage.removeItem("tw-custom-notice"); }
    catch (e) { return; }
    if (!box || !raw) return;
    var notice;
    try { notice = JSON.parse(raw); } catch (e) { return; }
    var head = make("p", "");
    head.appendChild(make("b", "", notice.title || "The workout"));
    head.appendChild(document.createTextNode(notice.own
      ? " is in the builder. Change anything you like, then save your changes over it, or save it as a new custom."
      : " is in the builder. Change anything you like, then send it to Tonal as your own custom."));
    box.appendChild(head);
    if (Array.isArray(notice.lines) && notice.lines.length) {
      var list = make("ul");
      notice.lines.forEach(function (line) { list.appendChild(make("li", "", String(line))); });
      box.appendChild(list);
    }
    box.hidden = false;
  })();
})();

// Plan Workout: a terse readout of a library workout's blocks, movements and sets, with the weight to expect for
// each set from your best 1RM and from your last session (the custom builder's suggested-weight math).
//
// Back-to-back sets that would be lifted the same way (same reps or time, mode, drop set and Tonal percentage) are
// shown as one line, "Sets 1–2". Burnout isn't shown: it doesn't change the weight you plan to lift.
// Three ways to read it: the full table, a compact list (one line per movement, for a phone), and a PNG image of
// the compact list.
(function () {
  "use strict";

  var H = window.TonalWebHistory, W = window.TonalWebWeightGrid;
  var app = document.getElementById("plan-app");
  var blocksEl = document.getElementById("plan-blocks");
  if (!app || !H || !W || !blocksEl) return;

  var MODE_NAMES = { SF: "Smart Flex", C: "Chains", E: "Eccentric" };
  var MODE_SHORT = { SF: "Flex", C: "Chains", E: "Ecc" };
  var VIEW_KEY = "tw-plan-view";
  var els = {
    loading: document.getElementById("plan-loading"),
    error: document.getElementById("plan-error"),
    body: document.getElementById("plan-body"),
    title: document.getElementById("plan-title"),
    meta: document.getElementById("plan-meta"),
    made: document.getElementById("plan-made"),
    print: document.getElementById("plan-print"),
    image: document.getElementById("plan-image"),
    copy: document.getElementById("plan-copy"),
    views: document.querySelectorAll("[data-plan-view]"),
    key: document.getElementById("plan-key")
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

  // ---- The numbers ----

  // { best, last } starting sets for a movement, as in the builder: working sets only, reps per side.
  function liftsOf(movement, history) {
    if (!history || movement.timed || !movement.onMachine) return null;
    var entry = history.byId[movement.movementId];
    if (!entry || !entry.sessions.length) return null;
    return W.sources(H.sessionsOf(entry, history.columns), function (set) {
      return movement.alternating ? Math.round(set.reps / 2) : set.reps;
    });
  }

  // The weight that matches this source at the set's reps and mode; scaled by Tonal's set percentage unless full.
  function weightFor(source, set, full) {
    if (!source || !set.reps) return null;
    var weight = W.weightAtReps(source.oneRepMax, set.reps, set.mode);
    return Math.round(full ? weight : weight * set.pct / 100);
  }

  // A working set Tonal programs below (or above) 100% on purpose: a lighter set, not a wrong suggestion.
  function isLight(set) { return !set.warmUp && set.pct !== 100; }

  function lightName(set) { return (set.pct < 100 ? "Light " : "Heavy ") + set.pct + "%"; }

  function lightTitle(set) {
    return "Tonal programs this set at " + set.pct + "% of your working weight on purpose, so it suggests a " +
      (set.pct < 100 ? "lighter" : "heavier") + " weight than usual. The big number is the " + set.pct +
      "% weight; \u201cfull\u201d is the weight that matches your 1RM or Last at these reps.";
  }

  function sameLift(a, b) {
    return a.warmUp === b.warmUp && a.reps === b.reps && a.seconds === b.seconds && a.mode === b.mode &&
      a.dropSet === b.dropSet && a.pct === b.pct;
  }

  // A movement's sets as lines: warm-ups, then runs of identical working sets ("Sets 1–2").
  function groupsOf(movement, lifts) {
    var groups = [], working = 0;
    movement.sets.forEach(function (set) {
      if (!set.warmUp) working += 1;
      var prev = groups[groups.length - 1];
      if (prev && !set.warmUp && !prev.set.warmUp && sameLift(prev.set, set)) {
        prev.to = working;
        return;
      }
      groups.push({ set: set, from: working, to: working });
    });
    groups.forEach(function (g) {
      g.label = g.set.warmUp ? "Warm-up" : g.from === g.to ? "Set " + g.from : "Sets " + g.from + "–" + g.to;
      g.short = g.set.warmUp ? "Warm" : g.from === g.to ? "Set " + g.from : "Sets " + g.from + "–" + g.to;
      g.best = weightFor(lifts && lifts.best, g.set);
      g.last = weightFor(lifts && lifts.last, g.set);
      g.bestFull = weightFor(lifts && lifts.best, g.set, true);
      g.lastFull = weightFor(lifts && lifts.last, g.set, true);
    });
    return groups;
  }

  function repsText(set, movement) {
    if (set.reps) return set.reps + (movement.alternating ? " ea" : "");
    if (set.seconds) return set.seconds + "s";
    return "—";
  }

  function noteFor(movement, lifts, history) {
    if (!movement.onMachine) return "Off the machine";
    if (movement.timed) return "Timed";
    if (history === null) return "Loading your history…";
    if (history === false) return "History unavailable";
    if (!lifts || !lifts.best) return "No working sets yet";
    var parts = ["1RM " + H.fmtNumber(lifts.best.oneRepMax, 1) + " (" + H.fmtDate(lifts.best.session.date) + ")"];
    if (lifts.last) parts.push("last " + H.fmtNumber(lifts.last.oneRepMax, 1) + " (" + H.fmtDate(lifts.last.session.date) + ")");
    return parts.join(" · ");
  }

  // Everything the three views draw: [{ number, movements: [{ movement, note, groups }] }].
  function model(plan, history) {
    return plan.blocks.map(function (block, i) {
      return {
        number: i + 1,
        movements: block.movements.map(function (movement) {
          var lifts = liftsOf(movement, history);
          return { movement: movement, note: noteFor(movement, lifts, history), groups: groupsOf(movement, lifts) };
        })
      };
    });
  }

  // "Ecc · Light 85%" for the compact view and image; "" for a plain set.
  function shortTags(set) {
    var tags = [];
    if (set.mode) tags.push(MODE_SHORT[set.mode]);
    if (set.dropSet) tags.push("Drop");
    if (isLight(set)) tags.push(lightName(set));
    return tags.join(" · ");
  }

  // ---- Full view: a table per block ----

  function modeTags(set) {
    var frag = document.createDocumentFragment();
    if (set.mode) frag.appendChild(make("span", "tag-inline plan-tag", MODE_NAMES[set.mode]));
    if (set.dropSet) frag.appendChild(make("span", "tag-inline plan-tag", "Drop set"));
    if (isLight(set)) {
      var light = make("span", "tag-inline plan-tag tag-light", lightName(set));
      light.title = lightTitle(set);
      frag.appendChild(light);
    }
    if (!frag.childNodes.length) frag.appendChild(document.createTextNode(set.warmUp ? "60%" : "Standard"));
    return frag;
  }

  function weightCell(tr, weight, full, set) {
    if (weight === null) return cell(tr, "—", "col-num plan-weight");
    if (!isLight(set)) return cell(tr, String(weight), "col-num plan-weight");
    var box = make("span", "plan-weight-light");
    box.appendChild(make("span", null, String(weight)));
    box.appendChild(make("small", "plan-full", "full " + full));
    box.title = lightTitle(set);
    return cell(tr, box, "col-num plan-weight");
  }

  function renderFull(blocks) {
    var out = document.createDocumentFragment();
    blocks.forEach(function (block) {
      var section = make("section", "plan-block");
      section.appendChild(make("h2", "plan-block-title", "Block " + block.number));
      var table = make("table", "data-table plan-table");
      var head = make("tr");
      ["Movement", "Set", "Reps", "Mode", "1RM", "Last"].forEach(function (label, c) {
        head.appendChild(make("th", c >= 4 ? "col-num" : "col-text", label));
      });
      var thead = make("thead"); thead.appendChild(head); table.appendChild(thead);
      var tbody = make("tbody");
      block.movements.forEach(function (m) {
        m.groups.forEach(function (g, s) {
          var tr = make("tr", s === 0 ? "plan-first" : "");
          if (s === 0) {
            var name = make("div", "plan-move");
            var link = make("a", null, m.movement.name);
            link.href = "/movements/" + encodeURIComponent(m.movement.movementId);
            name.appendChild(link);
            name.appendChild(make("small", "muted plan-source", m.note));
            cell(tr, name, "plan-move-cell").rowSpan = m.groups.length;
          }
          cell(tr, g.label);
          cell(tr, repsText(g.set, m.movement), "col-text");
          cell(tr, modeTags(g.set));
          weightCell(tr, g.best, g.bestFull, g.set);
          weightCell(tr, g.last, g.lastFull, g.set);
          tbody.appendChild(tr);
        });
      });
      table.appendChild(tbody);
      var wrap = make("div", "table-wrap"); wrap.appendChild(table);
      section.appendChild(wrap);
      out.appendChild(section);
    });
    return out;
  }

  // ---- Compact view: one line per movement ----

  // "Warm ×6 37/37" or "Sets 1–2 ×6 Ecc 62/62"; timed and unweighted sets show the time or reps only.
  function compactPart(g, m) {
    var amount = g.set.reps ? "×" + g.set.reps + (m.movement.alternating ? " ea" : "") : g.set.seconds ? g.set.seconds + "s" : "";
    return {
      text: g.short + " " + amount,
      tags: shortTags(g.set),
      weights: g.best === null ? "" : g.best + "/" + (g.last === null ? "—" : g.last),
      light: isLight(g.set) && g.best !== null
    };
  }

  function renderCompact(blocks) {
    var out = make("div", "plan-compact");
    out.appendChild(make("p", "plan-compact-key muted small", "Weights are 1RM / Last, in lbs."));
    blocks.forEach(function (block) {
      out.appendChild(make("h2", "plan-block-title", "Block " + block.number));
      var list = make("ul", "plan-compact-list");
      block.movements.forEach(function (m) {
        var li = make("li", "plan-compact-item");
        li.appendChild(make("span", "plan-compact-name", m.movement.name));
        var parts = make("span", "plan-compact-sets");
        m.groups.forEach(function (g) {
          var p = compactPart(g, m);
          var part = make("span", "plan-compact-part");
          part.appendChild(make("span", "plan-compact-label", p.text));
          if (p.tags) part.appendChild(make("span", "plan-compact-tags" + (p.light ? " is-light" : ""), p.tags));
          if (p.weights) part.appendChild(make("b", "plan-compact-weight" + (p.light ? " is-light" : ""), p.weights));
          parts.appendChild(part);
        });
        li.appendChild(parts);
        list.appendChild(li);
      });
      out.appendChild(list);
    });
    return out;
  }

  // ---- Image: the compact view drawn on a canvas, phone-width ----
  //
  // Laid out like the Compact view: a heading per block, then a rounded card with a row per movement, its name
  // on the left and its sets flowing to the right (wrapping onto more lines when they don't fit).

  var C = {
    bg: "#0d1014", card: "#151a20", line: "#262d35", text: "#f4f6f8", muted: "#9aa4af", faint: "#6b7580",
    accent: "#c8f031", light: "#f5b83d"
  };
  var FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif";
  var F = {
    kicker: "800 26px " + FONT, title: "800 54px " + FONT, meta: "500 28px " + FONT, key: "600 26px " + FONT,
    block: "800 26px " + FONT, name: "800 30px " + FONT, label: "500 25px " + FONT, tag: "500 21px " + FONT,
    weight: "800 30px " + FONT, foot: "500 22px " + FONT
  };

  function drawImage(blocks, workout) {
    var WIDTH = 1080, PAD = 48, CARD_PAD = 26, ROW_LINE = 46, NAME_COL = 300, PART_GAP = 30;
    var canvas = document.createElement("canvas");
    var ctx = canvas.getContext("2d");

    function width(text, font) { ctx.font = font; return ctx.measureText(text).width; }

    function wrap(text, font, max) {
      var rows = [], row = "";
      String(text).split(" ").forEach(function (word) {
        var next = row ? row + " " + word : word;
        if (width(next, font) > max && row) { rows.push(row); row = word; } else { row = next; }
      });
      if (row) rows.push(row);
      return rows;
    }

    // The pieces of one set group, left to right: [{ text, font, color, after }].
    function pieces(g, m) {
      var p = compactPart(g, m);
      var out = [{ text: p.text, font: F.label, color: C.muted, after: 10 }];
      if (p.tags) out.push({ text: p.tags, font: F.tag, color: p.light ? C.light : C.faint, after: 12 });
      if (p.weights) out.push({ text: p.weights, font: F.weight, color: p.light ? C.light : C.text, after: 0 });
      out.forEach(function (x) { x.w = width(x.text, x.font); });
      out.total = out.reduce(function (sum, x) { return sum + x.w + x.after; }, 0);
      return out;
    }

    // Where each movement's sets go: [[{ x, line, pieces }]] with x relative to the sets column.
    function rowLayout(m, setsWidth) {
      var placed = [], x = 0, line = 0;
      m.groups.forEach(function (g) {
        var ps = pieces(g, m);
        if (x > 0 && x + ps.total > setsWidth) { x = 0; line += 1; }
        placed.push({ x: x, line: line, pieces: ps });
        x += ps.total + PART_GAP;
      });
      return { placed: placed, lines: line + 1 };
    }

    // Measure everything first, so the canvas can be made exactly tall enough.
    var program = workout.program ? workout.program + (workout.week ? " · Week " + workout.week + ", Day " + (workout.day || "?") : "") : "";
    var title = els.title.textContent.trim();
    var meta = [workout.coach, workout.level, workout.type].filter(Boolean).join(" · ");
    var head = [];
    if (program) wrap(program.toUpperCase(), F.kicker, WIDTH - PAD * 2).forEach(function (t) { head.push({ text: t, font: F.kicker, color: C.accent, h: 38 }); });
    wrap(title, F.title, WIDTH - PAD * 2).forEach(function (t) { head.push({ text: t, font: F.title, color: C.text, h: 64 }); });
    if (meta) head.push({ text: meta, font: F.meta, color: C.muted, h: 42 });
    head.push({ text: "Weights are 1RM / Last, in lbs.", font: F.key, color: C.muted, h: 50 });

    var cardInner = WIDTH - PAD * 2 - CARD_PAD * 2;
    var layout = blocks.map(function (block) {
      return block.movements.map(function (m) {
        var nameW = width(m.movement.name, F.name);
        var setsX = Math.max(NAME_COL, nameW + 28);
        var rows = rowLayout(m, cardInner - setsX);
        return { m: m, setsX: setsX, rows: rows, h: rows.lines * ROW_LINE + 28 };
      });
    });

    var height = PAD;
    head.forEach(function (l) { height += l.h; });
    layout.forEach(function (rows) {
      height += 26 + 44;   // gap and block heading
      rows.forEach(function (r) { height += r.h; });
    });
    height += 30 + 30 + PAD;   // gap and footer

    canvas.width = WIDTH; canvas.height = Math.ceil(height);
    ctx.fillStyle = C.bg; ctx.fillRect(0, 0, WIDTH, canvas.height);
    ctx.textBaseline = "middle";

    var y = PAD;
    head.forEach(function (l) {
      ctx.font = l.font; ctx.fillStyle = l.color;
      ctx.fillText(l.text, PAD, y + l.h / 2);
      y += l.h;
    });

    function roundRect(x, top, w, h, r) {
      ctx.beginPath();
      ctx.moveTo(x + r, top); ctx.lineTo(x + w - r, top); ctx.quadraticCurveTo(x + w, top, x + w, top + r);
      ctx.lineTo(x + w, top + h - r); ctx.quadraticCurveTo(x + w, top + h, x + w - r, top + h);
      ctx.lineTo(x + r, top + h); ctx.quadraticCurveTo(x, top + h, x, top + h - r);
      ctx.lineTo(x, top + r); ctx.quadraticCurveTo(x, top, x + r, top);
      ctx.closePath();
    }

    layout.forEach(function (rows, b) {
      y += 26;
      ctx.font = F.block; ctx.fillStyle = C.muted;
      ctx.fillText("BLOCK " + blocks[b].number, PAD, y + 22);
      y += 44;
      var cardH = rows.reduce(function (sum, r) { return sum + r.h; }, 0);
      roundRect(PAD, y, WIDTH - PAD * 2, cardH, 18);
      ctx.fillStyle = C.card; ctx.fill();
      ctx.strokeStyle = C.line; ctx.lineWidth = 2; ctx.stroke();
      rows.forEach(function (r, i) {
        if (i) { ctx.fillStyle = C.line; ctx.fillRect(PAD + 2, y, WIDTH - PAD * 2 - 4, 2); }
        var left = PAD + CARD_PAD, mid = y + 14 + ROW_LINE / 2;
        ctx.font = F.name; ctx.fillStyle = C.text;
        ctx.fillText(r.m.movement.name, left, mid);
        r.rows.placed.forEach(function (part) {
          var x = left + r.setsX + part.x, lineY = mid + part.line * ROW_LINE;
          part.pieces.forEach(function (piece) {
            ctx.font = piece.font; ctx.fillStyle = piece.color;
            ctx.fillText(piece.text, x, lineY);
            x += piece.w + piece.after;
          });
        });
        y += r.h;
      });
    });

    y += 30;
    ctx.font = F.foot; ctx.fillStyle = C.faint;
    ctx.fillText("TonalWeb (unofficial) · planned " + H.fmtDate(new Date().toISOString().slice(0, 10)), PAD, y + 15);
    return canvas;
  }

  function fileName(title) {
    return (title || "workout").replace(/[^\w\- ]+/g, "").trim().replace(/\s+/g, "-").toLowerCase() + "-plan.png";
  }

  function saveImage() {
    if (!current) return;
    var title = els.title.textContent.trim();
    drawImage(current, plan.workout || {}).toBlob(function (blob) {
      if (!blob) return;
      var name = fileName(title);
      var file = typeof File === "function" ? new File([blob], name, { type: "image/png" }) : null;
      // On a phone, the share sheet offers Save Image; elsewhere, download the file.
      if (file && navigator.canShare && navigator.canShare({ files: [file] }) && /Mobi|Android|iPhone|iPad/.test(navigator.userAgent)) {
        navigator.share({ files: [file], title: title }).catch(function () {});
        return;
      }
      var a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = name;
      document.body.appendChild(a);
      a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
    }, "image/png");
  }

  // Puts the image on the clipboard, to paste into a text message or anywhere else. The ClipboardItem gets a
  // promise of the PNG so Safari still counts it as part of the click.
  function copyImage() {
    if (!current) return;
    var canvas = drawImage(current, plan.workout || {});
    var png = new Promise(function (resolve, reject) {
      canvas.toBlob(function (blob) { if (blob) resolve(blob); else reject(new Error("no image")); }, "image/png");
    });
    var label = els.copy.textContent;
    navigator.clipboard.write([new window.ClipboardItem({ "image/png": png })]).then(function () {
      els.copy.textContent = "Copied";
    }, function () {
      els.copy.textContent = "Couldn't copy";
    }).then(function () {
      setTimeout(function () { els.copy.textContent = label; }, 1800);
    });
  }

  // ---- Putting it together ----

  var plan = null, history = null, current = null;
  var view = "full";
  try { view = window.localStorage.getItem(VIEW_KEY) === "compact" ? "compact" : "full"; } catch (e) { /* private mode */ }

  function draw() {
    if (!plan) return;
    current = model(plan, history);
    blocksEl.replaceChildren(view === "compact" ? renderCompact(current) : renderFull(current));
    els.views.forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-plan-view") === view)); });
    if (els.key) els.key.hidden = view === "compact";

    // Explain the Light badge only when this workout has such a set, using its own percentage.
    var light = null;
    plan.blocks.forEach(function (b) { b.movements.forEach(function (m) { m.sets.forEach(function (set) {
      if (!light && isLight(set) && set.pct < 100) light = set;
    }); }); });
    var keyLight = document.getElementById("plan-key-light");
    if (keyLight) {
      keyLight.hidden = !light;
      if (light) document.getElementById("plan-key-badge").textContent = lightName(light);
    }
    var w = plan.workout || {};
    if (w.title) { els.title.textContent = w.title; document.title = w.title + " · Plan · TonalWeb (unofficial)"; }
    els.made.textContent = "Weights in lbs. Planned " + H.fmtDate(new Date().toISOString().slice(0, 10)) +
      (w.duration ? " · about " + Math.round(w.duration / 60) + " minutes" : "") + ".";
  }

  els.views.forEach(function (b) {
    b.addEventListener("click", function () {
      view = b.getAttribute("data-plan-view");
      try { window.localStorage.setItem(VIEW_KEY, view); } catch (e) { /* private mode */ }
      draw();
    });
  });
  if (els.print) els.print.addEventListener("click", function () { window.print(); });
  if (els.image) els.image.addEventListener("click", saveImage);
  // Copying images needs a secure page (HTTPS or localhost) and a browser that supports it.
  if (els.copy && window.isSecureContext && window.ClipboardItem && navigator.clipboard && navigator.clipboard.write) {
    els.copy.hidden = false;
    els.copy.addEventListener("click", copyImage);
  }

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
})();

// Library: every workout on Tonal, from Tonal Planner's saved copy, marked with the ones you've done. "Show" can add your
// own custom workouts, read from Tonal the first time they're asked for (they're yours, so never saved here).
(function () {
  "use strict";

  var H = window.TonalWebHistory;
  var app = document.getElementById("library-app");
  if (!app || !H) return;

  var PAGE = 300;
  var userId = app.getAttribute("data-user");
  var dataVersion = app.getAttribute("data-version");
  var els = {
    summary: document.getElementById("library-summary"),
    loading: document.getElementById("library-loading"),
    error: document.getElementById("library-error"),
    body: document.getElementById("library-body"),
    table: document.getElementById("library-table"),
    rows: document.querySelector("#library-table tbody"),
    empty: document.getElementById("table-empty"),
    more: document.getElementById("show-more"),
    clear: document.getElementById("f-clear"),
    programNames: document.getElementById("f-program-names"),
    move: document.getElementById("f-move"),
    moveList: document.getElementById("f-move-list"),
    picks: document.getElementById("move-picks"),
    chips: document.getElementById("move-chips"),
    moveNote: document.getElementById("move-note"),
    colCheck: document.getElementById("col-check"),
    batch: document.getElementById("batch-bar"),
    batchClear: document.getElementById("batch-clear"),
    batchDelete: document.getElementById("batch-delete"),
    batchNote: document.getElementById("batch-note")
  };
  var filters = {
    q: document.getElementById("f-search"),
    src: document.getElementById("f-src"),
    w: document.getElementById("f-window"),
    done: document.getElementById("f-done"),
    program: document.getElementById("f-program"),
    coach: document.getElementById("f-coach"),
    level: document.getElementById("f-level"),
    type: document.getElementById("f-type")
  };
  var DEFAULTS = { q: "", src: "tonal", w: "all", done: "", program: "", coach: "", level: "", type: "" };
  var TEXT_COLUMNS = { program: true, title: true, coach: true, type: true };

  var library = null;           // Tonal's workouts
  var customs = null;           // yours, once loaded
  var customsState = "idle";    // idle, loading, ready, failed
  var workouts = null;          // what the Show filter includes
  var movementNames = {};       // movement id -> name, from your history's movement list
  var done = {};                // workout id -> {count, last}
  var donePrograms = {};        // program id -> true
  var historyReady = false;
  var picked = [];              // movement ids a workout must all include
  var moveByName = {};          // lower-case movement name -> id, for the picker
  var sort = { key: "released", dir: "desc" };
  var picks = {};               // custom id -> title, picked to delete (a box on each; no select-all, on purpose)
  var bulk = false;             // Bulk Cleanup on: the boxes show
  var shown = PAGE;

  function readUrl() {
    var params = new URLSearchParams(window.location.search);
    Object.keys(filters).forEach(function (name) { if (params.has(name)) filters[name].value = params.get(name); });
    if (params.get("m")) picked = params.get("m").split(",").filter(Boolean);
    if (params.has("sort")) sort.key = params.get("sort");
    if (params.get("dir") === "asc" || params.get("dir") === "desc") sort.dir = params.get("dir");
  }

  function writeUrl() {
    var params = new URLSearchParams();
    Object.keys(filters).forEach(function (name) {
      var value = filters[name].value;
      if (value && value !== DEFAULTS[name]) params.set(name, value);
    });
    if (picked.length) params.set("m", picked.join(","));
    if (sort.key !== "released" || sort.dir !== "desc") { params.set("sort", sort.key); params.set("dir", sort.dir); }
    var query = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (query ? "?" + query : ""));
  }

  function uniqueSorted(list) {
    var seen = {};
    list.forEach(function (v) { if (v) seen[v] = true; });
    return Object.keys(seen).sort(function (a, b) { return a.localeCompare(b); });
  }

  function fillSelect(select, values, keepFirst) {
    while (select.options.length > keepFirst) select.remove(keepFirst);
    values.forEach(function (value) {
      var option = document.createElement("option");
      option.value = value;
      option.textContent = value;
      select.appendChild(option);
    });
  }

  function populateOptions() {
    var pending = new URLSearchParams(window.location.search);
    els.programNames.replaceChildren();
    uniqueSorted(workouts.map(function (w) { return w.program; })).forEach(function (name) {
      var option = document.createElement("option");
      option.value = name;
      option.textContent = name;
      els.programNames.appendChild(option);
    });
    fillSelect(filters.coach, uniqueSorted(workouts.map(function (w) { return w.coach; })), 1);
    fillSelect(filters.level, uniqueSorted(workouts.map(function (w) { return w.level; })), 1);
    fillSelect(filters.type, uniqueSorted(workouts.map(function (w) { return w.type; })), 1);
    ["program", "coach", "level", "type"].forEach(function (name) { if (pending.has(name)) filters[name].value = pending.get(name); });
  }

  function doneCount(w) { return (done[w.id] || {}).count || 0; }

  // Program workouts sort by program, then week and day, so a program reads in order.
  function programKey(w) {
    if (!w.program) return "";
    return w.program + " " + String(w.week || 0).padStart(3, "0") + String(w.day || 0).padStart(3, "0");
  }

  function value(w, key) {
    if (key === "program") return programKey(w);
    if (key === "done") return doneCount(w);
    return w[key];
  }

  // The rows the Show filter asks for; loads your customs the first time they're wanted.
  function pickSource() {
    var src = filters.src.value;
    if (src !== "tonal" && customsState === "idle") loadCustoms();
    var mine = src !== "tonal" && customs ? customs : [];
    workouts = (src === "mine" ? [] : library || []).concat(mine);
  }

  function loadCustoms() {
    customsState = "loading";
    fetch("/api/customs", { credentials: "same-origin" }).then(function (response) {
      if (response.status === 401) { window.location.href = "/login"; throw new Error("Signed out"); }
      if (!response.ok) throw new Error("Your customs couldn't be read from Tonal just now. Try again in a minute.");
      return response.json();
    }).then(function (result) {
      customs = result.workouts || [];
      customsState = "ready";
    }).catch(function (error) {
      customsState = "failed";
      els.error.textContent = error.message;
      els.error.hidden = false;
    }).then(function () {
      pickSource();
      populateOptions();
      populateMovements();
      render(false);
    });
  }

  function matches(w) {
    var start = H.windowStart(filters.w.value);
    if (start && (!w.released || w.released < start)) return false;
    if (historyReady && filters.done.value === "yes" && !doneCount(w)) return false;
    if (historyReady && filters.done.value === "no" && doneCount(w)) return false;
    var program = filters.program.value;
    if (program === ":single" && w.programId) return false;
    if (program === ":done" && (!w.programId || (historyReady && !donePrograms[w.programId]))) return false;
    if (program === ":not-done" && (!w.programId || (historyReady && donePrograms[w.programId]))) return false;
    if (program && program.charAt(0) !== ":" && w.program !== program) return false;
    if (filters.coach.value && w.coach !== filters.coach.value) return false;
    if (filters.level.value && w.level !== filters.level.value) return false;
    if (filters.type.value && w.type !== filters.type.value) return false;
    if (picked.length && picked.some(function (id) { return w.movements.indexOf(id) < 0; })) return false;
    var q = filters.q.value.trim().toLowerCase();
    if (q) {
      if (!w._search) {
        w._search = [w.title, w.program, w.coach, w.type, w.level].concat(
          w.movements.map(function (id) { return movementNames[id] || ""; })).join(" ").toLowerCase();
      }
      if (q.split(/\s+/).some(function (word) { return w._search.indexOf(word) < 0; })) return false;
    }
    return true;
  }

  function compare(a, b) {
    var x = value(a, sort.key), y = value(b, sort.key);
    var xEmpty = x === null || x === undefined || x === "", yEmpty = y === null || y === undefined || y === "";
    var result;
    if (xEmpty && yEmpty) result = 0;
    else if (xEmpty) return 1;
    else if (yEmpty) return -1;
    else result = typeof x === "string" ? x.localeCompare(y) : x - y;
    if (sort.dir === "desc") result = -result;
    // Ties (say, one program's workouts, all released together) read in program order.
    return result || programKey(a).localeCompare(programKey(b)) || (a.title || "").localeCompare(b.title || "");
  }

  function fmtDuration(seconds) {
    if (!seconds) return "—";
    return Math.round(seconds / 60) + "m";
  }

  function cell(tr, content, className) {
    var td = document.createElement("td");
    if (content instanceof Node) td.appendChild(content); else td.textContent = content;
    if (className) td.className = className;
    tr.appendChild(td);
    return td;
  }

  function filterLink(name, text, filterValue) {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "filter-link";
    button.textContent = text;
    button.title = "Show only " + filterValue;
    button.addEventListener("click", function () {
      filters[name].value = filterValue;
      render(true);
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
    return button;
  }

  function movementName(id) { return movementNames[id] || "Movement"; }

  // The picker lists only movements that some workout in the library is known to include.
  function populateMovements() {
    if (!workouts || !historyReady) return;
    var inLibrary = {};
    workouts.forEach(function (w) { w.movements.forEach(function (id) { inLibrary[id] = true; }); });
    var named = Object.keys(inLibrary).filter(function (id) { return movementNames[id]; }).map(function (id) {
      return { id: id, name: movementNames[id] };
    }).sort(function (a, b) { return a.name.localeCompare(b.name); });
    moveByName = {};
    var fragment = document.createDocumentFragment();
    named.forEach(function (m) {
      var key = m.name.toLowerCase();
      if (moveByName[key]) return;
      moveByName[key] = m.id;
      var option = document.createElement("option");
      option.value = m.name;
      fragment.appendChild(option);
    });
    els.moveList.replaceChildren(fragment);
    els.move.disabled = named.length === 0;
    els.move.placeholder = named.length ? "Add a movement" : "Movements unavailable";
  }

  function pickMovement() {
    var id = moveByName[els.move.value.trim().toLowerCase()];
    if (!id) return false;
    if (picked.indexOf(id) < 0) picked.push(id);
    els.move.value = "";
    render(true);
    return true;
  }

  function renderPicks() {
    els.picks.hidden = picked.length === 0;
    var fragment = document.createDocumentFragment();
    picked.forEach(function (id) {
      var chip = document.createElement("button");
      chip.type = "button";
      chip.className = "move-chip";
      chip.title = "Remove " + movementName(id);
      chip.textContent = movementName(id);
      var x = document.createElement("span");
      x.setAttribute("aria-hidden", "true");
      x.textContent = "×";
      chip.appendChild(x);
      chip.addEventListener("click", function () {
        picked = picked.filter(function (p) { return p !== id; });
        render(true);
        els.move.focus();
      });
      fragment.appendChild(chip);
    });
    els.chips.replaceChildren(fragment);
    els.moveNote.textContent = "Yoga, mobility and other workouts that Tonal lists without movements aren't included.";
  }

  function render(resetPaging) {
    if (!library) return;
    pickSource();
    if (resetPaging) shown = PAGE;
    renderPicks();
    var rows = workouts.filter(matches).sort(compare);
    var fragment = document.createDocumentFragment();
    var checks = bulk && filters.src.value !== "tonal";
    els.colCheck.hidden = !checks;
    rows.slice(0, shown).forEach(function (w) {
      var tr = document.createElement("tr");
      if (checks) {
        var box = document.createElement("td");
        box.className = "col-check";
        if (w.custom) {
          var input = document.createElement("input");
          input.type = "checkbox";
          input.checked = !!picks[w.id];
          input.setAttribute("aria-label", "Pick " + (w.title || "this custom") + " to delete");
          input.addEventListener("change", function () {
            if (input.checked) picks[w.id] = w.title || "Custom"; else delete picks[w.id];
            tr.classList.toggle("is-picked", input.checked);
            renderBatch();
          });
          tr.classList.toggle("is-picked", input.checked);
          box.appendChild(input);
        }
        tr.appendChild(box);
      }
      cell(tr, w.released ? H.fmtDate(w.released) : "—");
      var program = document.createDocumentFragment();
      if (w.program) {
        program.appendChild(filterLink("program", w.program, w.program));
        if (w.week || w.day) {
          var when = document.createElement("span");
          when.className = "tag-inline";
          when.textContent = "W" + (w.week || "?") + " · D" + (w.day || "?");
          program.appendChild(when);
        }
      } else {
        program.appendChild(document.createTextNode("—"));
      }
      cell(tr, program, "col-wrap");
      var title = document.createElement("span");
      var titleLink = document.createElement("a");
      titleLink.href = (w.custom ? "/customs/" : "/library/") + encodeURIComponent(w.id);
      titleLink.title = "Plan this workout";
      titleLink.textContent = w.title || (w.program && w.week ? "Week " + w.week + ", Day " + (w.day || "?") : "Workout");
      title.appendChild(titleLink);
      if (w.level) {
        var level = document.createElement("span");
        level.className = "tag-inline";
        level.textContent = w.level;
        title.appendChild(level);
      }
      cell(tr, title, "col-wrap");
      cell(tr, w.coach ? filterLink("coach", w.coach, w.coach) : "—");
      cell(tr, w.type || "—");
      cell(tr, fmtDuration(w.duration), "col-num");
      var count = doneCount(w);
      if (count) {
        var badge = document.createElement("span");
        badge.className = "tag-done";
        badge.textContent = count > 1 ? "Done " + count + "×" : "Done";
        badge.title = "Last done " + H.fmtDate(done[w.id].last);
        cell(tr, badge, "col-num");
      } else {
        cell(tr, historyReady ? "—" : "…", "col-num");
      }
      fragment.appendChild(tr);
    });
    els.rows.replaceChildren(fragment);
    els.empty.hidden = rows.length > 0;
    els.more.hidden = rows.length <= shown;
    els.more.textContent = "Show more (" + H.fmtNumber(rows.length - shown) + " left)";

    els.table.querySelectorAll("th[data-sort]").forEach(function (th) {
      var key = th.getAttribute("data-sort");
      th.setAttribute("aria-sort", key === sort.key ? (sort.dir === "asc" ? "ascending" : "descending") : "none");
    });
    var doneShown = rows.filter(doneCount).length;
    renderBatch();
    var loadingMine = filters.src.value !== "tonal" && customsState === "loading";
    els.summary.textContent = (loadingMine ? "Reading your customs from Tonal… " : "") +
      "Displaying " + H.fmtNumber(rows.length) + " of " + H.fmtNumber(workouts.length) +
      " workouts. " + (historyReady ? "You've done " + H.fmtNumber(doneShown) + " of them." : "Checking which you've done…");
    writeUrl();
  }

  els.table.querySelectorAll("th[data-sort]").forEach(function (th) {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "sort-button";
    while (th.firstChild) button.appendChild(th.firstChild);
    th.appendChild(button);
    button.addEventListener("click", function () {
      var key = th.getAttribute("data-sort");
      if (sort.key === key) sort.dir = sort.dir === "asc" ? "desc" : "asc";
      else { sort.key = key; sort.dir = TEXT_COLUMNS[key] ? "asc" : "desc"; }
      render(true);
    });
  });

  // ---- Deleting picked customs: a full list of names to confirm, then one request ----

  function pickedIds() { return Object.keys(picks); }

  // Your customs show a Bulk Cleanup button; it turns on a box per custom, and once some are ticked it
  // becomes "Delete X Custom Workouts". Cancel turns it all off.
  function renderBatch() {
    var n = pickedIds().length;
    var mine = filters.src.value !== "tonal" && customsState === "ready" && (customs || []).length > 0;
    if (!mine && !n) bulk = false;
    els.batch.hidden = !mine;
    els.batch.classList.toggle("is-active", bulk);
    els.batchClear.hidden = !bulk;
    var btn = els.batchDelete;
    btn.classList.toggle("btn-danger", n > 0);
    btn.classList.toggle("btn-ghost", n === 0);
    btn.textContent = n ? "Delete " + n + (n === 1 ? " Custom Workout" : " Custom Workouts") : "Bulk Cleanup";
    btn.disabled = deleting || n > MAX_DELETE || (bulk && !n);
    els.batchNote.textContent = n > MAX_DELETE ? "Delete up to " + MAX_DELETE + " at a time."
      : bulk && !n ? "Tick the customs you want to delete." : "";
  }

  var deleteDialog = null, deleting = false;
  var MAX_DELETE = 50;

  function askBatchDelete() {
    var ids = pickedIds();
    if (!ids.length) return;
    if (!deleteDialog) {
      deleteDialog = document.createElement("dialog");
      deleteDialog.className = "tw-dialog tw-dialog-mid tw-dialog-danger";
      deleteDialog.setAttribute("aria-labelledby", "batch-title");
      deleteDialog.innerHTML = '<div class="tw-dialog-head"><h2 id="batch-title"></h2></div>' +
        '<div class="tw-dialog-body"><p id="batch-text"></p><ol class="delete-list" id="batch-list"></ol>' +
        '<div class="alert alert-error" id="batch-error" role="alert" hidden></div></div>' +
        '<div class="tw-dialog-actions tw-dialog-actions-split">' +
        '<button type="button" class="btn btn-primary" id="batch-keep">Keep them</button>' +
        '<button type="button" class="btn btn-danger btn-tiny" id="batch-go">Delete</button></div>';
      document.body.appendChild(deleteDialog);
      document.getElementById("batch-keep").addEventListener("click", function () { deleteDialog.close(); });
      document.getElementById("batch-go").addEventListener("click", runBatchDelete);
      deleteDialog.addEventListener("cancel", function (event) { if (deleting) event.preventDefault(); });
    }
    document.getElementById("batch-title").textContent = "Delete " + ids.length +
      (ids.length === 1 ? " custom" : " customs") + " from Tonal?";
    document.getElementById("batch-text").textContent = "These will be permanently removed from your Custom " +
      "Workouts on Tonal. This can't be undone. Workouts you've already done with them stay in your history.";
    var list = document.getElementById("batch-list");
    list.replaceChildren();
    ids.forEach(function (id) {
      var li = document.createElement("li");
      li.textContent = picks[id];
      list.appendChild(li);
    });
    document.getElementById("batch-error").hidden = true;
    var go = document.getElementById("batch-go");
    go.textContent = "Delete " + ids.length;
    go.disabled = false;
    document.getElementById("batch-keep").disabled = false;
    deleteDialog.showModal();
    document.getElementById("batch-keep").focus();
  }

  function runBatchDelete() {
    var ids = pickedIds();
    var go = document.getElementById("batch-go"), keep = document.getElementById("batch-keep");
    var error = document.getElementById("batch-error");
    deleting = true;
    go.disabled = keep.disabled = true;
    go.textContent = "Deleting " + ids.length + "…";
    error.hidden = true;
    fetch("/api/customs/delete", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify({ ids: ids })
    }).then(function (response) {
      if (response.status === 401) { window.location.href = "/login"; throw new Error("Your session ended."); }
      return response.json().catch(function () { return {}; }).then(function (data) {
        if (!response.ok) throw new Error(data.message || "Nothing was deleted just now. Try again in a minute.");
        return data;
      });
    }).then(function (data) {
      var gone = {};
      (data.deleted || []).forEach(function (id) { gone[id] = true; delete picks[id]; });
      customs = (customs || []).filter(function (w) { return !gone[w.id]; });
      // The builder shouldn't offer to save over a custom that's gone.
      var C = window.TonalWebCustom;
      if (C) {
        var current = C.load();
        if (current.editing && gone[current.editing.id]) { delete current.editing; C.save(current); }
      }
      var failed = data.failed || [];
      if (!failed.length) bulk = false;
      showBatchResult((data.deleted || []).length, failed);
      deleteDialog.close();
      render(false);
    }).catch(function (err) {
      error.textContent = err.message;
      error.hidden = false;
      go.disabled = keep.disabled = false;
      go.textContent = "Delete " + ids.length;
    }).finally(function () { deleting = false; renderBatch(); });
  }

  function showBatchResult(count, failed) {
    var box = document.getElementById("batch-result");
    if (!box) {
      box = document.createElement("div");
      box.id = "batch-result";
      box.setAttribute("role", "status");
      els.batch.parentNode.insertBefore(box, els.batch);
    }
    box.className = "alert " + (failed.length ? "alert-error" : "alert-ok");
    box.replaceChildren(document.createTextNode("Deleted " + count + (count === 1 ? " custom" : " customs") + " from Tonal."));
    if (failed.length) {
      box.appendChild(document.createTextNode(" " + (failed.length === 1 ? "1 wasn't" : failed.length + " weren't") +
        " (still picked):"));
      var list = document.createElement("ul");
      failed.forEach(function (f) {
        var li = document.createElement("li");
        li.textContent = (f.title || "A custom") + " — " + f.message;
        list.appendChild(li);
      });
      box.appendChild(list);
    }
  }

  els.batchDelete.addEventListener("click", function () {
    if (!bulk) { bulk = true; render(false); return; }
    askBatchDelete();
  });
  els.batchClear.addEventListener("click", function () { picks = {}; bulk = false; render(false); });

  els.more.addEventListener("click", function () { shown += PAGE; render(false); });
  var searchTimer = null;
  filters.q.addEventListener("input", function () { clearTimeout(searchTimer); searchTimer = setTimeout(function () { render(true); }, 150); });
  Object.keys(filters).forEach(function (name) { if (name !== "q") filters[name].addEventListener("change", function () { render(true); }); });
  // Your customs bring their own types and movements to the other filters.
  filters.src.addEventListener("change", function () { pickSource(); populateOptions(); populateMovements(); render(true); });
  els.move.addEventListener("change", pickMovement);
  els.move.addEventListener("keydown", function (event) {
    if (event.key === "Enter") { event.preventDefault(); pickMovement(); }
    if (event.key === "Backspace" && !els.move.value && picked.length) { picked.pop(); render(true); }
  });
  els.clear.addEventListener("click", function () {
    picked = [];
    els.move.value = "";
    Object.keys(filters).forEach(function (name) { filters[name].value = DEFAULTS[name]; });
    render(true);
  });

  readUrl();

  // Back from deleting a custom: say it's gone.
  try {
    var notice = window.sessionStorage.getItem("tw-library-notice");
    window.sessionStorage.removeItem("tw-library-notice");
    if (notice) {
      var box = document.createElement("div");
      box.className = "alert alert-ok";
      box.setAttribute("role", "status");
      box.textContent = notice;
      els.summary.parentNode.insertBefore(box, els.summary);
    }
  } catch (e) { /* storage off */ }

  fetch("/api/library", { credentials: "same-origin" }).then(function (response) {
    if (response.status === 401) { window.location.href = "/login"; throw new Error("Signed out"); }
    if (!response.ok) throw new Error("The library couldn't be loaded (" + response.status + ").");
    return response.json();
  }).then(function (result) {
    library = result.workouts || [];
    // Movements Tonal's list leaves out, so your history may not name them.
    Object.keys(result.movementNames || {}).forEach(function (id) {
      if (!movementNames[id]) movementNames[id] = result.movementNames[id];
    });
    if (!library.length && filters.src.value === "tonal") {
      els.summary.textContent = "The library hasn't been downloaded yet. It fills in after the next sign-in.";
      return;
    }
    pickSource();
    populateOptions();
    populateMovements();
    els.body.hidden = false;
    render(true);
  }).catch(function (error) {
    els.error.textContent = error.message;
    els.error.hidden = false;
  }).finally(function () {
    els.loading.hidden = true;
  });

  // Your history marks what you've done; the library shows without it while it loads.
  H.load(userId, false, dataVersion).then(function (history) {
    (history.movements || []).forEach(function (m) { movementNames[m.id] = m.name; });
    (history.workouts || []).forEach(function (w) {
      if (w.workoutId) {
        var entry = done[w.workoutId] || (done[w.workoutId] = { count: 0, last: "" });
        entry.count += 1;
        if (w.date > entry.last) entry.last = w.date;
      }
      if (w.programId) donePrograms[w.programId] = true;
    });
    historyReady = true;
    (library || []).concat(customs || []).forEach(function (w) { delete w._search; });
    populateMovements();
    render(false);
  }).catch(function () {
    historyReady = true;
    render(false);
  });
})();

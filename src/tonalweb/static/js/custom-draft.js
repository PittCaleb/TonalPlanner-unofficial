// The current custom workout: one draft per signed-in user, kept in this browser (localStorage) so it survives
// closing the tab. It never goes to Tonal Planner's server. Every page loads this file: it puts a ⊕ button next to each
// link to a movement, adds that movement to the draft's last block, and keeps the nav's count up to date.
(function () {
  "use strict";

  var userId = document.body.getAttribute("data-user");
  if (!userId) return;

  var KEY = "tw-custom:" + userId;
  var DEFAULT_SETS = 3;
  var MAX_SETS = 10;
  var listeners = [];

  function uid() { return Math.random().toString(36).slice(2, 10); }

  function emptyDraft() { return { v: 1, title: "", blocks: [newBlock()] }; }

  function newBlock(sets) { return { id: uid(), sets: sets || DEFAULT_SETS, items: [] }; }

  function clampSets(n) { return Math.max(1, Math.min(MAX_SETS, Math.round(Number(n) || DEFAULT_SETS))); }

  // Anything odd in storage (an old shape, a hand edit) is repaired rather than trusted.
  function normalize(draft) {
    if (!draft || typeof draft !== "object" || !Array.isArray(draft.blocks)) return emptyDraft();
    var clean = { v: 1, title: typeof draft.title === "string" ? draft.title.slice(0, 80) : "", blocks: [] };
    // Editing one of your own customs (from its plan page): saving can replace it on Tonal.
    var ed = draft.editing;
    if (ed && typeof ed.id === "string" && ed.id && typeof ed.title === "string") {
      clean.editing = { id: ed.id, title: ed.title.slice(0, 80) };
    }
    draft.blocks.forEach(function (b) {
      if (!b || typeof b !== "object") return;
      var block = { id: typeof b.id === "string" ? b.id : uid(), sets: clampSets(b.sets), items: [] };
      (Array.isArray(b.items) ? b.items : []).forEach(function (it) {
        if (!it || typeof it.movementId !== "string") return;
        block.items.push({
          id: typeof it.id === "string" ? it.id : uid(),
          movementId: it.movementId,
          name: typeof it.name === "string" ? it.name : "Movement",
          targets: Array.isArray(it.targets) ? it.targets.filter(function (n) { return n > 0; }).map(Number) : null,
          warmUp: !!it.warmUp, flex: !!it.flex, eccentric: !!it.eccentric, chains: !!it.chains,
          spotter: !!it.spotter, burnout: !!it.burnout, dropSet: !!it.dropSet,
          dropLast: !!it.dropLast,  // drop set on the last set only (blocks of 2+ sets)
          timed: !!it.timed  // a lift done for time (seconds) rather than reps
        });
        // One weight mode at a time, as on Tonal: an older draft with several keeps the first.
        var item = block.items[block.items.length - 1], seen = false;
        ["flex", "eccentric", "chains"].forEach(function (m) { if (item[m]) { if (seen) item[m] = false; seen = true; } });
      });
      clean.blocks.push(block);
    });
    if (!clean.blocks.length) clean.blocks.push(newBlock());
    return clean;
  }

  function load() {
    try { return normalize(JSON.parse(window.localStorage.getItem(KEY))); }
    catch (e) { return emptyDraft(); }
  }

  function save(draft) {
    var clean = normalize(draft);
    try { window.localStorage.setItem(KEY, JSON.stringify(clean)); } catch (e) { /* storage full or off */ }
    notify(clean);
    return clean;
  }

  function count(draft) {
    return (draft || load()).blocks.reduce(function (n, b) { return n + b.items.length; }, 0);
  }

  function movementIds(draft) {
    var ids = {};
    (draft || load()).blocks.forEach(function (b) { b.items.forEach(function (it) { ids[it.movementId] = true; }); });
    return ids;
  }

  function add(movementId, name, blockIndex) {
    var draft = load();
    var index = typeof blockIndex === "number" && draft.blocks[blockIndex] ? blockIndex : draft.blocks.length - 1;
    // Spotter starts on for every new movement (Caleb's default); it can be turned off per movement.
    draft.blocks[index].items.push({ id: uid(), movementId: movementId, name: name, targets: null, spotter: true });
    save(draft);
    return index;
  }

  function onChange(callback) { listeners.push(callback); }

  function notify(draft) {
    refreshButtons(draft);
    listeners.forEach(function (cb) { cb(draft); });
  }

  // Another tab changed the draft.
  window.addEventListener("storage", function (event) {
    if (event.key === KEY) notify(load());
  });

  // ---- ⊕ buttons next to every movement link ----

  function makeButton(movementId, name) {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "add-move";
    button.setAttribute("data-movement-id", movementId);
    button.setAttribute("data-movement-name", name);
    button.setAttribute("aria-label", "Add " + name + " to your custom workout");
    button.title = "Add to your custom workout";
    button.textContent = "+";
    return button;
  }

  function decorate() {
    var links = document.querySelectorAll('a[href^="/movements/"]:not([data-add-done])');
    if (!links.length) return;
    var inDraft = movementIds();
    links.forEach(function (a) {
      a.setAttribute("data-add-done", "");
      if (a.closest("[data-no-add], .site-nav")) return;
      var id = decodeURIComponent(a.getAttribute("href").slice("/movements/".length).split(/[?#]/)[0]);
      if (!id) return;
      var button = makeButton(id, a.textContent.trim());
      if (inDraft[id]) button.classList.add("is-in");
      a.insertAdjacentElement("afterend", button);
    });
  }

  function refreshButtons(draft) {
    var inDraft = movementIds(draft);
    document.querySelectorAll(".add-move").forEach(function (button) {
      button.classList.toggle("is-in", !!inDraft[button.getAttribute("data-movement-id")]);
    });
    document.querySelectorAll("[data-custom-count]").forEach(function (badge) {
      var n = count(draft);
      badge.textContent = n ? String(n) : "";
      badge.hidden = !n;
    });
  }

  // Capture phase, so a click on ⊕ inside a clickable table row doesn't also open the row's link.
  document.addEventListener("click", function (event) {
    var button = event.target.closest && event.target.closest(".add-move");
    if (!button) return;
    event.preventDefault();
    event.stopPropagation();
    var name = button.getAttribute("data-movement-name");
    var block = add(button.getAttribute("data-movement-id"), name);
    toast(name, block);
    button.classList.remove("just-added");
    void button.offsetWidth;  // restart the pop animation
    button.classList.add("just-added");
  }, true);

  // ---- "Added" toast ----

  var toastEl = null, toastTimer = null;

  function toast(name, blockIndex) {
    if (document.getElementById("custom-app")) return;  // the builder page shows the change itself
    if (!toastEl) {
      toastEl = document.createElement("div");
      toastEl.className = "custom-toast";
      toastEl.setAttribute("role", "status");
      document.body.appendChild(toastEl);
    }
    toastEl.replaceChildren();
    toastEl.appendChild(document.createTextNode("Added " + name + " to Block " + (blockIndex + 1) + ". "));
    var link = document.createElement("a");
    link.href = "/custom";
    link.textContent = "Open custom (" + count() + ")";
    toastEl.appendChild(link);
    toastEl.classList.add("is-shown");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove("is-shown"); }, 3500);
  }

  var pending = false;
  new MutationObserver(function () {
    if (pending) return;
    pending = true;
    window.requestAnimationFrame(function () { pending = false; decorate(); });
  }).observe(document.body, { childList: true, subtree: true });

  window.TonalWebCustom = {
    load: load, save: save, add: add, count: count, onChange: onChange, newBlock: newBlock, uid: uid,
    clampSets: clampSets, MAX_SETS: MAX_SETS, makeButton: makeButton
  };

  decorate();
  refreshButtons(load());
})();

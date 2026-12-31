// Every Tonal Planner page: signing out forgets the workout history this tab holds and tells other open
// Tonal Planner tabs to forget theirs; and this tab hands its copy to a new tab of the same signed-in user,
// so opening another tab doesn't re-read Tonal. Tabs talk over a same-origin BroadcastChannel.
// The copy saved between visits (saved-history.js) outlives signing out; it's deleted here once it's turned off.
(function () {
  "use strict";

  var PREFIX = "tw-";
  var channel = window.BroadcastChannel ? new window.BroadcastChannel("tonalweb") : null;

  function forget() {
    try {
      for (var i = window.sessionStorage.length - 1; i >= 0; i--) {
        var key = window.sessionStorage.key(i);
        if (key && key.indexOf(PREFIX) === 0) window.sessionStorage.removeItem(key);
      }
    } catch (e) { /* storage unavailable */ }
  }

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form || form.getAttribute("action") !== "/logout") return;
    forget();
    if (channel) channel.postMessage({ type: "forget" });
  });

  // Turned off in Settings, maybe on another device: delete what this browser had saved.
  if (window.TonalWebSavedHistory && document.body.getAttribute("data-save-history") === "0") {
    window.TonalWebSavedHistory.remove(document.body.getAttribute("data-user"));
  }

  // The notice that the privacy page changed: shown once, and gone for good however it's closed.
  var notice = document.getElementById("privacy-notice");
  if (notice) {
    notice.addEventListener("close", function () {
      fetch("/api/privacy-notice-seen", { method: "POST", credentials: "same-origin", keepalive: true,
        headers: { "Content-Type": "application/json" }, body: "{}" }).catch(function () { /* shown once more */ });
    });
    notice.querySelector("[data-close]").addEventListener("click", function () { notice.close(); });
    notice.querySelector("a").addEventListener("click", function () { notice.close(); });
    notice.showModal();
  }

  // The nav's menus (each a <details>) open by themselves. Keep one open at a time, and close it on a
  // click outside it or on Escape.
  var menus = Array.prototype.slice.call(document.querySelectorAll("[data-nav-menu]"));
  menus.forEach(function (menu) {
    menu.addEventListener("toggle", function () {
      if (!menu.open) return;
      menus.forEach(function (other) { if (other !== menu) other.open = false; });
    });
  });
  if (menus.length) {
    // A link to a section of this same page doesn't load anything, so the menu has to be closed for it.
    menus.forEach(function (menu) {
      menu.addEventListener("click", function (event) { if (event.target.closest("a")) menu.open = false; });
    });
    document.addEventListener("click", function (event) {
      menus.forEach(function (menu) { if (menu.open && !menu.contains(event.target)) menu.open = false; });
    });
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      menus.forEach(function (menu) {
        if (!menu.open) return;
        menu.open = false;
        menu.querySelector("summary").focus();
      });
    });
  }

  if (!channel) return;
  channel.addEventListener("message", function (event) {
    var msg = event.data || {};
    if (msg.type === "forget") { forget(); return; }
    if (msg.type !== "want" || !msg.userId) return;
    var raw = null;
    try { raw = window.sessionStorage.getItem("tw-history:" + msg.userId); } catch (e) { return; }
    if (!raw) return;
    var copy;
    try { copy = JSON.parse(raw); } catch (e) { return; }
    if (copy.userId !== msg.userId || String(copy.version) !== String(msg.version)) return;
    channel.postMessage({ type: "have", id: msg.id, userId: msg.userId, version: msg.version, raw: raw });
  });
})();

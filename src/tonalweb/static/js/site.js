// Every Tonal Planner page: signing out forgets the workout history this tab holds and tells other open
// Tonal Planner tabs to forget theirs; and this tab hands its copy to a new tab of the same signed-in user,
// so opening another tab doesn't re-read Tonal. Tabs talk over a same-origin BroadcastChannel;
// nothing is written anywhere that outlives the tab.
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

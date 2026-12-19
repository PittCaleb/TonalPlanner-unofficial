// Signing out also forgets any workout history this tab was holding.
(function () {
  "use strict";
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form || form.getAttribute("action") !== "/logout") return;
    try {
      for (var i = window.sessionStorage.length - 1; i >= 0; i--) {
        var key = window.sessionStorage.key(i);
        if (key && key.indexOf("tw-") === 0) window.sessionStorage.removeItem(key);
      }
    } catch (e) { /* storage unavailable */ }
  });
})();

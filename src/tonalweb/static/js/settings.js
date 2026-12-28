// The Settings page: the name shown on the site, and whether this browser keeps your history between visits.
(function () {
  "use strict";

  var form = document.getElementById("settings-form");
  if (!form) return;
  var Saved = window.TonalWebSavedHistory;
  var user = document.body.getAttribute("data-user");
  var name = document.getElementById("display-name");
  var keep = document.getElementById("save-history");
  var result = document.getElementById("settings-result");
  var status = document.getElementById("saved-status");
  var remove = document.getElementById("delete-saved");
  var submit = form.querySelector("button[type='submit']");

  function say(text, ok) {
    result.textContent = text;
    result.className = "alert " + (ok ? "alert-ok" : "alert-error");
    result.hidden = false;
  }

  function showSaved() {
    return Saved.get(user).then(function (data) {
      remove.hidden = !data;
      status.textContent = data
        ? "This browser has " + data.workouts.length.toLocaleString() + " workouts saved, as of "
          + new Date(data.loadedAt).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) + "."
        : "Nothing is saved in this browser right now.";
    });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    submit.disabled = true;
    fetch("/api/settings", {
      method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ displayName: name.value, saveLocalHistory: keep.checked })
    }).then(function (response) {
      if (response.status === 401) { window.location.href = "/login"; throw new Error("Please sign in again."); }
      return response.json().then(function (body) {
        if (!response.ok) throw new Error(body.message || "Your settings couldn't be saved. Please try again.");
        return body;
      });
    }).then(function (saved) {
      name.value = saved.displayName;
      document.body.setAttribute("data-save-history", saved.saveLocalHistory ? "1" : "0");
      return (saved.saveLocalHistory ? Promise.resolve() : Saved.remove(user)).then(showSaved).then(function () {
        say("Saved.", true);
      });
    }).catch(function (error) {
      say(error instanceof TypeError ? "We couldn't reach Tonal Planner. Please try again in a minute." : error.message, false);
    }).then(function () { submit.disabled = false; });
  });

  remove.addEventListener("click", function () {
    Saved.remove(user).then(showSaved).then(function () { say("Deleted from this browser.", true); });
  });

  showSaved();
})();

// The 7-day "put it on your Tonal calendar" dialog, shared by the custom builder (after sending), the plan page
// and the workout page. One click on a day schedules the workout there; Not now (or ×, Esc, the backdrop) skips.
// Tonal's calendar follows UTC dates, so late in the US evening today is greyed out.
//
//   TonalWebSchedule.ask({ workoutId, title, sent: true }) -> Promise of "YYYY-MM-DD" or null
//   (updated: true instead of sent, after saving changes over an existing custom)
//   <button data-schedule-workout="id" data-schedule-title="Name" data-schedule-status="element-id">Schedule</button>
(function () {
  "use strict";

  var DAYS = 7;   // today and the next 6 days
  var dialog = null;
  var resolveAnswer = null;

  function make(tag, className, text) {
    var el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined && text !== null) el.textContent = text;
    return el;
  }

  function isoDay(d) {
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }

  function dayLabel(iso) {
    var p = iso.split("-").map(Number);
    return new Date(p[0], p[1] - 1, p[2]).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
  }

  function build() {
    dialog = make("dialog", "tw-dialog tw-dialog-mid");
    dialog.id = "schedule-dialog";
    dialog.setAttribute("aria-labelledby", "schedule-title");
    dialog.setAttribute("aria-describedby", "schedule-text");
    var head = make("div", "tw-dialog-head");
    var h2 = make("h2", "", "Schedule workout");
    h2.id = "schedule-title";
    var x = make("button", "icon-btn", "\u00d7");
    x.type = "button";
    x.setAttribute("data-close", "");
    x.setAttribute("aria-label", "Close");
    head.append(h2, x);
    var body = make("div", "tw-dialog-body");
    var text = make("p");
    text.id = "schedule-text";
    var ask = make("p", "schedule-ask", "Put it on your Tonal calendar? Pick a day:");
    ask.id = "schedule-ask";
    var days = make("div", "day-picker");
    days.id = "schedule-days";
    days.setAttribute("role", "group");
    days.setAttribute("aria-label", "Day to schedule it");
    var note = make("p", "schedule-note muted");
    note.id = "schedule-note";
    note.hidden = true;
    var error = make("div", "alert alert-error");
    error.id = "schedule-error";
    error.setAttribute("role", "alert");
    error.hidden = true;
    body.append(text, ask, days, note, error);
    var actions = make("div", "tw-dialog-actions");
    var later = make("button", "btn btn-ghost btn-small", "Not now");
    later.type = "button";
    later.setAttribute("data-close", "");
    actions.append(later);
    dialog.append(head, body, actions);
    document.body.appendChild(dialog);

    dialog.addEventListener("close", function () {
      var value = dialog.returnValue;
      if (resolveAnswer) resolveAnswer(/^\d{4}-\d{2}-\d{2}$/.test(value) ? value : null);
      resolveAnswer = null;
    });
    dialog.addEventListener("cancel", function (event) {   // Esc while it's saving would lose the answer
      if (dialog.classList.contains("is-busy")) event.preventDefault();
    });
    dialog.addEventListener("click", function (event) {
      if (dialog.classList.contains("is-busy")) return;
      if (event.target.closest("[data-close]")) return dialog.close();
      var r = dialog.getBoundingClientRect();   // a click on the backdrop lands on the dialog itself, outside its box
      if (event.target === dialog && (event.clientX < r.left || event.clientX > r.right ||
          event.clientY < r.top || event.clientY > r.bottom)) dialog.close();
    });
  }

  function ask(opts) {
    if (!dialog) build();
    if (dialog.open) return Promise.resolve(null);
    var workoutId = opts.workoutId;
    var after = opts.sent || opts.updated;
    document.getElementById("schedule-title").textContent = opts.updated ? "Changes saved" : opts.sent ? "Sent to Tonal" : "Schedule workout";
    var text = document.getElementById("schedule-text");
    var name = make("strong", "dialog-name", opts.title || "This workout");
    text.replaceChildren.apply(text, opts.updated
      ? [document.createTextNode("Your changes to "), name, document.createTextNode(" are saved on Tonal.")]
      : opts.sent
      ? [name, document.createTextNode(" is in your Custom Workouts on Tonal.")]
      : [document.createTextNode("Pick a day to put "), name, document.createTextNode(" on your Tonal calendar:")]);
    document.getElementById("schedule-ask").hidden = !after;
    var days = document.getElementById("schedule-days");
    var note = document.getElementById("schedule-note");
    var error = document.getElementById("schedule-error");
    error.hidden = true;
    var utcToday = new Date().toISOString().slice(0, 10);
    var now = new Date();
    var buttons = [];
    var late = false;
    for (var i = 0; i < DAYS; i++) {
      var d = new Date(now.getFullYear(), now.getMonth(), now.getDate() + i);
      var iso = isoDay(d);
      var b = make("button", "day-btn" + (i === 0 ? " is-today" : ""));
      b.type = "button";
      b.setAttribute("data-day", iso);
      b.setAttribute("aria-label", (i === 0 ? "Today, " : "") + dayLabel(iso));
      b.append(make("small", "", i === 0 ? "Today" : d.toLocaleDateString("en-US", { weekday: "short" })),
               make("b", "", String(d.getDate())),
               make("small", "", d.toLocaleDateString("en-US", { month: "short" })));
      if (iso < utcToday) { b.disabled = true; late = true; b.title = "Tonal's calendar has already moved on to tomorrow."; }
      buttons.push(b);
    }
    days.replaceChildren.apply(days, buttons);
    note.hidden = !late;
    note.textContent = late ? "Tonal's calendar runs on UTC time, so this late in the day it has already moved on to tomorrow." : "";

    days.onclick = function (event) {
      var picked = event.target.closest(".day-btn");
      if (!picked || picked.disabled || dialog.classList.contains("is-busy")) return;
      var day = picked.getAttribute("data-day");
      dialog.classList.add("is-busy");
      buttons.forEach(function (b) { b.dataset.wasDisabled = b.disabled ? "1" : ""; b.disabled = true; });
      picked.classList.add("is-busy");
      error.hidden = true;
      fetch("/api/calendar/schedule", { method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ workoutId: workoutId, date: day }) })
        .then(function (response) {
          if (response.status === 401) { window.location.href = "/login"; throw new Error("Your session ended."); }
          return response.json().catch(function () { return {}; }).then(function (data) {
            if (!response.ok) throw new Error(data.message || "It couldn't be put on your calendar. Try again in a minute.");
            return data;
          });
        })
        .then(function (data) {
          dialog.classList.remove("is-busy");
          dialog.close(data.date || day);
        })
        .catch(function (err) {
          error.textContent = err.message;
          error.hidden = false;
          buttons.forEach(function (b) { b.disabled = b.dataset.wasDisabled === "1"; });
          dialog.classList.remove("is-busy");
        })
        .finally(function () { picked.classList.remove("is-busy"); });
    };
    dialog.returnValue = "";
    dialog.showModal();
    (buttons.filter(function (b) { return !b.disabled; })[0] || buttons[0]).focus();
    return new Promise(function (resolve) { resolveAnswer = resolve; });
  }

  // Schedule buttons on workout pages.
  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-schedule-workout]");
    if (!button) return;
    var status = document.getElementById(button.getAttribute("data-schedule-status") || "");
    ask({ workoutId: button.getAttribute("data-schedule-workout"), title: button.getAttribute("data-schedule-title") })
      .then(function (day) {
        if (!day || !status) return;
        status.textContent = "On your Tonal calendar for " + dayLabel(day) + ".";
        status.hidden = false;
      });
  });

  window.TonalWebSchedule = { ask: ask, dayLabel: dayLabel };
})();

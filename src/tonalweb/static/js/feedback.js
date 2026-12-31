// The Feedback page: sends the form, and keeps what was typed if that fails.
(function () {
  "use strict";

  var form = document.getElementById("feedback-form");
  if (!form) return;
  var result = document.getElementById("feedback-result");
  var submit = form.querySelector("button[type='submit']");

  function value(id) { return document.getElementById(id).value; }

  function say(text, ok) {
    result.textContent = text;
    result.className = "alert " + (ok ? "alert-ok" : "alert-error");
    result.hidden = false;
    result.scrollIntoView({ block: "nearest" });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    submit.disabled = true;
    result.hidden = true;
    fetch("/api/feedback", {
      method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({
        kind: value("fb-kind"), headline: value("fb-headline"), details: value("fb-details"),
        page: value("fb-page"), email: value("fb-email"), website: value("fb-website")
      })
    }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (body) {
        if (!response.ok) throw new Error(body.message || "Your message couldn't be sent. Please try again.");
      });
    }).then(function () {
      var reply = value("fb-email").trim() !== "";
      form.reset();
      form.hidden = true;
      say("Thank you! Your message was sent." + (reply ? " If it needs a reply, it'll come by email." : ""), true);
    }).catch(function (error) {
      say(error instanceof TypeError ? "We couldn't reach Tonal Planner. Please try again in a minute." : error.message, false);
    }).then(function () { submit.disabled = false; });
  });
})();

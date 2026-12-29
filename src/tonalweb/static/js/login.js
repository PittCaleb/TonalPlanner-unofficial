// The sign-in page: send the sign-in once, wait in line first if it's busy, and show or hide the password.
(() => {
  const form = document.querySelector("form[action='/login']");
  const dialog = document.getElementById("line-dialog");
  const CHECK_EVERY = 3000;
  let ticket = null;    // our place in line
  let timer = null;
  let turn = 0;         // goes up when a wait ends, so an answer still on its way is ignored

  function buttons(off) {
    form.querySelectorAll("button[type='submit']").forEach((b) => { b.disabled = off || b.hasAttribute("data-off"); });
  }

  // Asks the server whether to sign in now. Only the email is sent; the password stays in the form until it's our turn.
  function ask(body) {
    return fetch("/api/line", { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), keepalive: "leave" in body })
      .then((response) => {
        if (response.ok) return response.json();
        const error = new Error("The line didn't answer");
        error.status = response.status;
        throw error;
      });
  }

  function send() {
    turn += 1;
    ticket = null;
    clearTimeout(timer);
    if (dialog.open) {
      dialog.querySelector("[data-line-waiting]").hidden = true;
      document.getElementById("line-go").hidden = false;
      document.getElementById("line-leave").hidden = true;
    }
    form.submit();   // doesn't run the submit handler below again
  }

  function stop() {
    turn += 1;
    clearTimeout(timer);
    ticket = null;
    delete form.dataset.sent;
    buttons(false);
    if (dialog.open) dialog.close();
  }

  function wait(ahead) {
    const text = ahead === 0 ? "You're next" : ahead === 1 ? "1 person is ahead of you" : ahead + " people are ahead of you";
    const shown = document.getElementById("line-ahead");
    if (shown.textContent !== text) shown.textContent = text;
    dialog.querySelector("[data-line-waiting]").hidden = false;
    document.getElementById("line-go").hidden = true;
    document.getElementById("line-leave").hidden = false;
    if (!dialog.open) dialog.showModal();
    clearTimeout(timer);
    timer = setTimeout(check, CHECK_EVERY);
  }

  function answered(mine, answer) {
    if (mine !== turn) return;
    if (answer.go) { send(); return; }
    if (answer.gone) { join(); return; }   // away too long, or the site restarted
    ticket = answer.ticket;
    wait(answer.ahead);
  }

  function join() {
    const mine = turn;
    ask({ email: form.elements.email.value }).then((answer) => answered(mine, answer), (error) => {
      if (mine !== turn) return;
      // Not waiting yet: let the sign-in itself say what's wrong. Already waiting: keep trying.
      if (!dialog.open || error.status) send(); else { clearTimeout(timer); timer = setTimeout(join, CHECK_EVERY); }
    });
  }

  function check() {
    clearTimeout(timer);
    const mine = turn;
    ask({ ticket: ticket }).then((answer) => answered(mine, answer), () => {
      if (mine === turn) timer = setTimeout(check, CHECK_EVERY);
    });
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (form.dataset.sent) return;
    form.dataset.sent = "1";
    buttons(true);
    join();
  });

  function leave() {
    if (ticket) ask({ leave: ticket }).catch(() => { /* it's given up by itself in a while */ });
    stop();
  }
  document.getElementById("line-leave").addEventListener("click", leave);
  dialog.addEventListener("cancel", (event) => event.preventDefault());   // Escape shouldn't cost anyone their place
  dialog.addEventListener("close", () => { if (ticket) leave(); });

  // A phone stops checking while it's locked: check as soon as it's back.
  document.addEventListener("visibilitychange", () => { if (!document.hidden && ticket) check(); });
  // Coming back with the Back button shows the page as it was left; let it be sent again.
  window.addEventListener("pageshow", (event) => { if (event.persisted) stop(); else if (!form.dataset.sent) buttons(false); });
})();

document.querySelectorAll("[data-reveal]").forEach((button) => {
  const input = document.getElementById(button.dataset.reveal);
  if (!input) return;
  button.addEventListener("click", () => {
    const showing = input.type === "text";
    input.type = showing ? "password" : "text";
    button.textContent = showing ? "Show" : "Hide";
    button.setAttribute("aria-pressed", String(!showing));
  });
});

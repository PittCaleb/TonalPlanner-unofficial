// Show / hide the password field, and send the sign-in only once. No other script runs on this page.
document.querySelectorAll("form[action='/login']").forEach((form) => {
  form.addEventListener("submit", (event) => {
    if (form.dataset.sent) { event.preventDefault(); return; }
    form.dataset.sent = "1";
    form.querySelectorAll("button[type='submit'], button:not([type])").forEach((b) => { b.disabled = true; });
  });
});
// Coming back with the Back button shows the page as it was left; let it be sent again.
window.addEventListener("pageshow", () => {
  document.querySelectorAll("form[action='/login']").forEach((form) => {
    delete form.dataset.sent;
    form.querySelectorAll("button[type='submit']").forEach((b) => { b.disabled = b.hasAttribute("data-off"); });
  });
});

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

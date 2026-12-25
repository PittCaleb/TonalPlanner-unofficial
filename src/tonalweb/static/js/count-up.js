// Counts numbers up (green) or down (red) from what they were before your last workout to what they are now. Every
// number in a run shares one clock, so however far each has to go, they all start and finish together: a score up 3
// takes three steps in the time one up 1 takes one.
(function () {
  "use strict";

  var DURATION = 2400;          // ms, for every number in a run
  var HOLD = 900;               // how long the color stays on after landing, for numbers that don't keep it
  // false: plays on every load. true: once per workout on each page, remembered in this browser (localStorage), which
  // the privacy page would then need to mention. The switch to use if this becomes a user preference.
  var ONCE_PER_WORKOUT = false;

  function fmt(n) { return Math.round(n).toLocaleString("en-US"); }

  // The whole number to show at this fraction (0 to 1) of the run. Each step lasts equally long, and the last one
  // lands exactly at the end.
  function valueAt(from, to, fraction) {
    if (fraction >= 1) return to;
    var steps = Math.floor(Math.abs(to - from) * Math.max(0, fraction));
    return from + (to > from ? steps : -steps);
  }

  // ---- Once per workout, when that's on: which change was last shown in each place ----

  function seenKey(user, place) { return "tw-counted:" + place + ":" + user; }
  function alreadyShown(user, place, mark) {
    if (!ONCE_PER_WORKOUT) return false;
    try { return window.localStorage.getItem(seenKey(user, place)) === String(mark); } catch (e) { return false; }
  }
  function remember(user, place, mark) {
    if (!ONCE_PER_WORKOUT) return;
    try { window.localStorage.setItem(seenKey(user, place), String(mark)); } catch (e) { /* it just plays again */ }
  }

  function reducedMotion() {
    return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  // ---- A run ----

  // Green for a number that went up, red for one that went down.
  function color(node, change) {
    if (change) node.classList.add("count-up", change > 0 ? "count-up-rise" : "count-up-fall");
  }

  // items: [{node, from, to, keepColor}]. Unchanged numbers are left alone.
  function run(items) {
    items = items.filter(function (x) { return x.node && isFinite(x.from) && isFinite(x.to) && x.from !== x.to; });
    if (!items.length || reducedMotion()) return;
    items.forEach(function (x) {
      x.final = x.node.textContent;
      color(x.node, x.to - x.from);
      x.node.textContent = fmt(x.from);
    });
    var start = null;
    function frame(now) {
      if (start === null) start = now;
      var fraction = (now - start) / DURATION;
      items.forEach(function (x) {
        x.node.textContent = fraction >= 1 ? x.final : fmt(valueAt(x.from, x.to, fraction));
      });
      if (fraction < 1) { window.requestAnimationFrame(frame); return; }
      window.setTimeout(function () {
        items.forEach(function (x) { if (!x.keepColor) x.node.classList.remove("count-up-rise", "count-up-fall"); });
      }, HOLD);
    }
    window.requestAnimationFrame(frame);
  }

  // ---- When to start ----

  function onScreen(node) {
    var box = node.getBoundingClientRect();
    return box.height > 0 && box.top < window.innerHeight && box.bottom > 0;
  }

  // Calls back once the tab is showing and, with a node, once that node is on screen.
  function whenSeen(node, callback) {
    if (document.hidden) {
      document.addEventListener("visibilitychange", function again() {
        if (document.hidden) return;
        document.removeEventListener("visibilitychange", again);
        whenSeen(node, callback);
      });
      return;
    }
    if (!node || onScreen(node) || !window.IntersectionObserver) { callback(); return; }
    var observer = new window.IntersectionObserver(function (entries) {
      if (!entries.some(function (e) { return e.isIntersecting; })) return;
      observer.disconnect();
      callback();
    }, { threshold: 0.4 });
    observer.observe(node);
  }

  window.TonalWebCountUp = {
    DURATION: DURATION, valueAt: valueAt, color: color, run: run, whenSeen: whenSeen, onScreen: onScreen,
    alreadyShown: alreadyShown, remember: remember
  };
})();

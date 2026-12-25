// Counts numbers up (green) or down (red) from what they were before your last workout to what they are now, with a
// short run of rising notes when a score went up. Every number in a run shares one clock, so however far each has to
// go, they all start and finish together: a score up 3 takes three steps in the time one up 1 takes one.
(function () {
  "use strict";

  var DURATION = 2400;          // ms, for every number in a run
  var HOLD = 900;               // how long the color stays on after landing
  var MAX_NOTES = 12;
  var SCALE = [0, 2, 4, 7, 9];  // major pentatonic: any run of it upward sounds cheerful
  var ROOT = 523.25;            // C5

  function fmt(n) { return Math.round(n).toLocaleString("en-US"); }

  // The whole number to show at this fraction (0 to 1) of the run. Each step lasts equally long, and the last one
  // lands exactly at the end.
  function valueAt(from, to, fraction) {
    if (fraction >= 1) return to;
    var steps = Math.floor(Math.abs(to - from) * Math.max(0, fraction));
    return from + (to > from ? steps : -steps);
  }

  // ---- Once per workout: remembers, in this browser only, which change was last shown in each place ----

  function seenKey(user, place) { return "tw-counted:" + place + ":" + user; }
  function alreadyShown(user, place, mark) {
    try { return window.localStorage.getItem(seenKey(user, place)) === String(mark); } catch (e) { return false; }
  }
  function remember(user, place, mark) {
    try { window.localStorage.setItem(seenKey(user, place), String(mark)); } catch (e) { /* it just plays again */ }
  }

  function reducedMotion() {
    return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  // ---- Sound ----

  function noteFrequency(i) {
    return ROOT * Math.pow(2, (12 * Math.floor(i / SCALE.length) + SCALE[i % SCALE.length]) / 12);
  }

  // One note per point gained by the biggest riser, the last as its number lands. Browsers can refuse sound until
  // you've clicked on the site; then it stays silent rather than playing late.
  function playRise(points) {
    var Audio = window.AudioContext || window.webkitAudioContext;
    if (!Audio) return;
    var count = Math.min(MAX_NOTES, points), ctx;
    try { ctx = new Audio(); } catch (e) { return; }
    var began = performance.now(), scheduled = false;
    function schedule() {
      var late = (performance.now() - began) / 1000;
      if (scheduled || ctx.state !== "running" || late > 0.3) return;
      scheduled = true;
      for (var i = 0; i < count; i++) {
        var at = Math.max(ctx.currentTime, ctx.currentTime + (DURATION / 1000) * (i + 1) / count - late);
        var osc = ctx.createOscillator(), gain = ctx.createGain();
        osc.type = "triangle";
        osc.frequency.value = noteFrequency(i);
        gain.gain.setValueAtTime(0.0001, at);
        gain.gain.exponentialRampToValueAtTime(0.12, at + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.4);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(at);
        osc.stop(at + 0.45);
      }
    }
    if (ctx.state === "running") schedule();
    else if (ctx.resume) ctx.resume().then(schedule, function () { /* not allowed: stay silent */ });
    window.setTimeout(function () { ctx.close(); }, DURATION + 1000);
  }

  // ---- A run ----

  // items: [{node, from, to, sound}]. Unchanged numbers are left alone; sound: true lets a rise play its notes.
  function run(items) {
    items = items.filter(function (x) { return x.node && isFinite(x.from) && isFinite(x.to) && x.from !== x.to; });
    if (!items.length || reducedMotion()) return;
    items.forEach(function (x) {
      x.final = x.node.textContent;
      x.node.classList.add("count-up", x.to > x.from ? "count-up-rise" : "count-up-fall");
      x.node.textContent = fmt(x.from);
    });
    var points = Math.max.apply(null, items.map(function (x) { return x.sound ? Math.round(x.to - x.from) : 0; }));
    if (points > 0) playRise(points);
    var start = null;
    function frame(now) {
      if (start === null) start = now;
      var fraction = (now - start) / DURATION;
      items.forEach(function (x) {
        x.node.textContent = fraction >= 1 ? x.final : fmt(valueAt(x.from, x.to, fraction));
      });
      if (fraction < 1) { window.requestAnimationFrame(frame); return; }
      window.setTimeout(function () {
        items.forEach(function (x) { x.node.classList.remove("count-up-rise", "count-up-fall"); });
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
    DURATION: DURATION, valueAt: valueAt, run: run, whenSeen: whenSeen, onScreen: onScreen,
    alreadyShown: alreadyShown, remember: remember
  };
})();

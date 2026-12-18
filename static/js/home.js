// Home page motion. Without JavaScript, or if the visitor asks for less motion, everything shows in its finished state.
(function () {
  var root = document.documentElement;
  var calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ---- Sample question: Read, Choose, See why, Remember ----
  (function () {
    var hero = document.getElementById("hero");
    var play = document.querySelector(".play");
    var card = play.querySelector(".play-card");
    var cursor = play.querySelector(".cursor");
    var tabs = Array.from(play.querySelectorAll(".play-tabs button"));
    var pause = play.querySelector(".play-pause");
    var key = play.querySelector(".key"), check = play.querySelector(".play-check");
    var STATES = ["picked", "checked", "why", "learn"];

    function set(on) { STATES.forEach(function (s) { play.classList.toggle(s, on.includes(s)); }); }

    function point(target, atX) {
      var c = card.getBoundingClientRect(), t = target.getBoundingClientRect();
      cursor.style.transform = "translate(" + (t.left - c.left + t.width * atX) + "px," + (t.top - c.top + t.height * 0.55) + "px)";
    }
    function tap() {
      cursor.classList.remove("tap");
      void cursor.getBoundingClientRect();
      cursor.classList.add("tap");
    }

    // each part: how it starts, how long it stays, and what happens during it (times in ms)
    var parts = [
      { start: [], ms: 3000, steps: [] },
      { start: [], ms: 3600, steps: [
        [50, function () { cursor.classList.add("on"); point(key, 0.62); }],
        [1050, function () { tap(); set(["picked"]); }],
        [1600, function () { point(check, 0.55); }],
        [2500, tap],
        [2750, function () { set(["picked", "checked"]); cursor.classList.remove("on"); }]
      ] },
      { start: ["picked", "checked"], ms: 5600, steps: [[150, function () { set(["picked", "checked", "why"]); }]] },
      { start: ["picked", "checked", "why"], ms: 6200, steps: [[50, function () { set(STATES); }]] }
    ];
    var now = 0, t = 0, done = 0, running = false, visible = true, last = 0;

    function go(i) {
      now = i;
      t = 0;
      done = 0;
      cursor.classList.remove("on");
      set(parts[i].start);
      tabs.forEach(function (b, k) {
        if (k === i) b.setAttribute("aria-current", "step");
        else b.removeAttribute("aria-current");
        b.querySelector("i").style.transform = "scaleX(" + (k < i ? 1 : 0) + ")";
      });
    }

    function finish(i) { // jump straight to the end of one part
      go(i);
      parts[i].steps.forEach(function (s) { s[1](); });
      t = parts[i].ms;
      done = parts[i].steps.length;
      cursor.classList.remove("on");
      tabs[i].querySelector("i").style.transform = "scaleX(1)";
    }

    function tick(time) {
      var dt = Math.min(time - last, 100);
      last = time;
      requestAnimationFrame(tick);
      if (!running || !visible) return;
      t += dt;
      var part = parts[now];
      while (done < part.steps.length && part.steps[done][0] <= t) part.steps[done++][1]();
      tabs[now].querySelector("i").style.transform = "scaleX(" + Math.min(1, t / part.ms) + ")";
      if (t >= part.ms) go((now + 1) % parts.length);
    }

    function setRunning(on) {
      running = on;
      pause.textContent = on ? "Pause" : "Play";
      root.classList.toggle("paused", !on);
    }

    play.querySelector(".play-tabs").hidden = false;
    tabs.forEach(function (b, i) { b.addEventListener("click", function () { setRunning(false); finish(i); }); });
    if (calm) { finish(2); return; }

    // keep the tallest height from the start, so the page never jumps while it plays
    function hold() {
      var had = STATES.filter(function (s) { return play.classList.contains(s); });
      play.classList.add("measure");
      card.style.minHeight = "";
      set(["picked", "checked", "why"]);
      var h = card.offsetHeight;
      set(had);
      card.style.minHeight = h + "px";
      void card.offsetHeight;
      play.classList.remove("measure");
    }
    play.classList.add("measure");
    set([]);
    hold();
    document.fonts.ready.then(hold);
    var width = window.innerWidth;
    window.addEventListener("resize", function () {
      if (window.innerWidth === width) return; // phones resize when the address bar hides
      width = window.innerWidth;
      hold();
    });

    pause.hidden = false;
    pause.addEventListener("click", function () { setRunning(!running); });
    new IntersectionObserver(function (e) { visible = e[0].isIntersecting; }).observe(hero);
    go(0);
    setRunning(true);
    requestAnimationFrame(function (time) { last = time; tick(time); });
  })();

  if (calm) return;
  root.classList.add("motion");

  // ---- Cards lean towards the mouse, with a soft light under it ----
  if (window.matchMedia("(hover: hover) and (pointer: fine)").matches) {
    document.querySelectorAll(".tilt").forEach(function (el) {
      el.addEventListener("pointermove", function (e) {
        var r = el.getBoundingClientRect();
        var x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
        var most = r.width > 420 ? 3 : 8; // degrees: big cards move less
        el.classList.add("over");
        el.style.setProperty("--rx", (0.5 - y) * 2 * most + "deg");
        el.style.setProperty("--ry", (x - 0.5) * 2 * most + "deg");
        el.style.setProperty("--mx", x * 100 + "%");
        el.style.setProperty("--my", y * 100 + "%");
      });
      el.addEventListener("pointerleave", function () { el.classList.remove("over"); });
    });
  }

  // ---- Numbers that count up ----
  function countUp(el) {
    var clock = "clock" in el.dataset, end = Number(clock ? el.dataset.clock : el.dataset.count), began = null;
    function text(n) { return clock ? Math.floor(n / 60) + ":" + String(n % 60).padStart(2, "0") : String(n); }
    function frame(time) {
      if (began === null) began = time;
      var p = Math.min(1, (time - began) / 1300);
      el.textContent = text(Math.round(end * (1 - Math.pow(1 - p, 3))));
      if (p < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }
  function countAll(box) { box.querySelectorAll("[data-count], [data-clock]").forEach(countUp); }

  // ---- How it works: the picture follows the step being read ----
  var steps = Array.from(document.querySelectorAll(".how-step"));
  var stage = document.querySelector(".how-stage");
  var scenes = steps.map(function (s) { return s.querySelector(".scene"); });
  var wide = window.matchMedia("(min-width: 1025px)");
  var active = -1;

  function activate(i) {
    if (i === active) return;
    active = i;
    steps.forEach(function (s, k) { s.classList.toggle("now", k === i); s.classList.toggle("past", k < i); });
    scenes.forEach(function (s, k) { s.classList.toggle("show", k === i); });
    countAll(scenes[i]);
  }
  function nearest() {
    if (!wide.matches) return;
    var mid = window.innerHeight / 2, best = 0, gap = Infinity;
    steps.forEach(function (s, k) {
      var r = s.getBoundingClientRect(), d = Math.abs(r.top + r.height / 2 - mid);
      if (d < gap) { gap = d; best = k; }
    });
    activate(best);
  }
  var queued = false;
  window.addEventListener("scroll", function () {
    if (queued) return;
    queued = true;
    requestAnimationFrame(function () { queued = false; nearest(); });
  }, { passive: true });

  // ---- Things that appear once, when scrolled to ----
  var seen = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      if (!e.isIntersecting) return;
      var scene = e.target.classList.contains("scene");
      if (scene && wide.matches) return;
      seen.unobserve(e.target);
      e.target.classList.add(scene ? "show" : "in");
      countAll(e.target);
    });
  }, { threshold: 0.25 });
  document.querySelectorAll(".reveal").forEach(function (el) { seen.observe(el); });

  function place() { // wide screens share one picture area; small screens show a picture under each step
    active = -1;
    scenes.forEach(function (s, k) {
      s.classList.remove("show");
      (wide.matches ? stage : steps[k]).appendChild(s);
      seen.unobserve(s);
      if (!wide.matches) seen.observe(s);
    });
    root.classList.toggle("staged", wide.matches);
    nearest();
  }
  place();
  wide.addEventListener("change", place);
})();

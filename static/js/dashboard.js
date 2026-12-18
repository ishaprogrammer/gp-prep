// Dashboard: weekly score chart, "show more" buttons and the exam date form.

// ---- Weekly score chart ----
(function () {
  var box = document.getElementById("trend");
  if (!box) return;
  var weeks = JSON.parse(document.getElementById("trend-data").textContent);
  var SERIES = [{ exam: "AKT", css: "akt" }, { exam: "KFP", css: "kfp" }];
  var NS = "http://www.w3.org/2000/svg";
  var tip, cross, dots, geo, current = -1;

  // The scale fits the scores, in steps of 10, so small changes are easy to see
  var scores = [];
  weeks.forEach(function (w) { SERIES.forEach(function (s) { if (w[s.exam].score !== null) scores.push(w[s.exam].score); }); });
  if (!scores.length) scores = [50];
  var low = Math.max(0, Math.floor((Math.min.apply(null, scores) - 5) / 10) * 10);
  var high = Math.min(100, Math.ceil((Math.max.apply(null, scores) + 5) / 10) * 10);
  while (high - low < 40) { if (high < 100) high += 10; if (high - low < 40 && low > 0) low -= 10; }
  var step = high - low > 50 ? 20 : 10;
  var ticks = [];
  for (var t = Math.ceil(low / step) * step; t <= high; t += step) ticks.push(t);

  function el(name, attrs, parent, text) {
    var node = document.createElementNS(NS, name);
    Object.keys(attrs).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (text !== undefined) node.textContent = text;
    parent.appendChild(node);
    return node;
  }

  function draw() {
    var W = box.clientWidth, H = 250;
    var pad = { top: 14, right: 78, bottom: 30, left: 44 };
    var x = function (i) { return pad.left + i * (W - pad.left - pad.right) / (weeks.length - 1); };
    var y = function (v) { return pad.top + (high - v) * (H - pad.top - pad.bottom) / (high - low); };
    geo = { x: x, y: y, W: W };
    box.replaceChildren();
    var svg = el("svg", { width: W, height: H, viewBox: "0 0 " + W + " " + H }, box);

    ticks.forEach(function (v) {
      el("line", { x1: pad.left, x2: W - pad.right, y1: y(v), y2: y(v), class: "grid" }, svg);
      el("text", { x: pad.left - 10, y: y(v) + 4, class: "tick", "text-anchor": "end" }, svg, v + "%");
    });
    var every = x(1) - x(0) < 52 ? 2 : 1; // fewer dates on small screens
    weeks.forEach(function (w, i) {
      if ((weeks.length - 1 - i) % every) return;
      el("text", { x: x(i), y: H - 8, class: "tick", "text-anchor": "middle" }, svg, i === weeks.length - 1 ? "Today" : w.label);
    });
    cross = el("line", { y1: pad.top, y2: H - pad.bottom, class: "cross", visibility: "hidden" }, svg);

    dots = [];
    var ends = [];
    SERIES.forEach(function (s) {
      var path = "", last = null, pen = false;
      weeks.forEach(function (w, i) {
        var v = w[s.exam].score;
        if (v === null) { pen = false; return; } // a week with no answers leaves a gap
        path += (pen ? "L" : "M") + x(i) + " " + y(v);
        pen = true;
        last = { i: i, v: v };
      });
      if (!last) return;
      el("path", { d: path, class: "line line-" + s.css, pathLength: 1 }, svg);
      weeks.forEach(function (w, i) {
        var v = w[s.exam].score;
        if (v !== null) dots.push({ i: i, node: el("circle", { cx: x(i), cy: y(v), r: 4, class: "dot dot-" + s.css }, svg) });
      });
      ends.push({ x: x(last.i) + 12, y: y(last.v) + 4, text: s.exam + " " + last.v + "%" });
    });
    // keep the two end labels apart when the scores are close
    if (ends.length === 2 && Math.abs(ends[0].y - ends[1].y) < 17 && ends[0].x === ends[1].x) {
      var mid = (ends[0].y + ends[1].y) / 2, top = ends[0].y <= ends[1].y ? 0 : 1;
      ends[top].y = mid - 8.5;
      ends[1 - top].y = mid + 8.5;
    }
    ends.forEach(function (e) { el("text", { x: e.x, y: e.y, class: "end-label" }, svg, e.text); });

    tip = document.createElement("div");
    tip.className = "tip";
    tip.hidden = true;
    box.appendChild(tip);
    current = -1;
  }

  function show(i) {
    if (i === current) return;
    current = i;
    var w = weeks[i], px = geo.x(i);
    cross.setAttribute("x1", px);
    cross.setAttribute("x2", px);
    cross.setAttribute("visibility", "visible");
    dots.forEach(function (d) { d.node.setAttribute("r", d.i === i ? 6 : 4); });
    tip.replaceChildren();
    var head = document.createElement("p");
    head.textContent = w.range;
    tip.appendChild(head);
    SERIES.forEach(function (s) {
      var row = document.createElement("div"), key = document.createElement("i"), val = document.createElement("strong"), lab = document.createElement("span");
      key.className = "key-" + s.css;
      val.textContent = w[s.exam].score === null ? "No answers" : w[s.exam].score + "%";
      lab.textContent = s.exam + (w[s.exam].questions ? ", " + w[s.exam].questions + " questions" : "");
      row.append(key, val, lab);
      tip.appendChild(row);
    });
    tip.hidden = false;
    var left = px + 14;
    if (left + tip.offsetWidth > geo.W) left = px - tip.offsetWidth - 14;
    tip.style.left = Math.max(0, left) + "px";
  }

  function hide() {
    current = -1;
    cross.setAttribute("visibility", "hidden");
    tip.hidden = true;
    dots.forEach(function (d) { d.node.setAttribute("r", 4); });
  }

  box.addEventListener("pointermove", function (e) {
    var px = e.clientX - box.getBoundingClientRect().left, best = 0;
    weeks.forEach(function (_, i) { if (Math.abs(geo.x(i) - px) < Math.abs(geo.x(best) - px)) best = i; });
    show(best);
  });
  box.addEventListener("pointerleave", hide);
  box.addEventListener("focus", function () { if (current < 0) show(weeks.length - 1); });
  box.addEventListener("blur", hide);
  box.addEventListener("keydown", function (e) {
    var step = e.key === "ArrowLeft" ? -1 : e.key === "ArrowRight" ? 1 : 0;
    if (!step) return;
    e.preventDefault();
    show(Math.min(weeks.length - 1, Math.max(0, (current < 0 ? weeks.length - 1 : current) + step)));
  });

  var drawn = 0;
  new ResizeObserver(function () {
    if (box.clientWidth === drawn) return;
    if (drawn) box.classList.add("still"); // only animate the first time
    drawn = box.clientWidth;
    draw();
  }).observe(box);
})();

// ---- Show more / show less ----
document.querySelectorAll("[data-more]").forEach(function (btn) {
  var rows = document.getElementById(btn.dataset.more), more = btn.textContent;
  btn.addEventListener("click", function () {
    rows.hidden = !rows.hidden;
    btn.setAttribute("aria-expanded", String(!rows.hidden));
    btn.textContent = rows.hidden ? more : "Show less";
  });
});

// ---- Subjects: sort, and open or close all ----
(function () {
  var list = document.querySelector(".subject-list");
  var all = Array.from(list.children);
  document.getElementById("sort-subjects").addEventListener("change", function () {
    var by = this.value;
    all.sort(function (a, b) { return a.dataset[by] - b.dataset[by]; }).forEach(function (s) { list.appendChild(s); });
  });
  var button = document.querySelector(".open-all");
  button.addEventListener("click", function () {
    var open = button.textContent === "Open all";
    all.forEach(function (s) { s.open = open; });
    button.textContent = open ? "Close all" : "Open all";
  });
})();

// ---- Exam date ----
(function () {
  var form = document.getElementById("exam-date-form");
  if (!form) return;
  var error = form.querySelector(".form-error");
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    error.textContent = "";
    fetch("/dashboard/exam-date?value=" + encodeURIComponent(form.querySelector("input").value), { method: "POST" })
      .then(function (r) {
        if (r.ok) return location.reload();
        error.textContent = r.status === 401 ? "Please log in again." : "Choose a date after today, within three years.";
      })
      .catch(function () { error.textContent = "Could not save. Please try again."; });
  });
})();

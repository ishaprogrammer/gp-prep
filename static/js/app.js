// Runs on every page: theme button, search, exam switch, student menu and login form.

function keep(key, value) {
  try { localStorage.setItem(key, value); } catch (e) { /* storage blocked: the page still works */ }
}
function kept(key) {
  try { return localStorage.getItem(key); } catch (e) { return null; }
}

// ---- Light and dark theme. The new theme spreads out of the button like paint ----
(function () {
  var root = document.documentElement;
  var button = document.querySelector(".theme-btn");
  var busy = false;

  function isDark() { return root.dataset.theme === "dark"; }

  function set(dark) {
    if (dark) root.dataset.theme = "dark";
    else delete root.dataset.theme;
    document.querySelector("[name=theme-color]").content = dark ? "#101e2a" : "#ffffff";
    button.setAttribute("aria-pressed", String(dark));
  }

  // One outline of the paint: a circle with a soft, uneven edge. "t" makes the edge move as it grows.
  function outline(x, y, size, t) {
    var points = [];
    for (var i = 0; i < 260; i++) {
      var a = i / 260 * 2 * Math.PI;
      var r = size * (1 + 0.085 * Math.sin(3 * a + 1 + 1.6 * t) + 0.05 * Math.sin(5 * a - 2.2 * t) + 0.022 * Math.sin(11 * a + 3 * t));
      points.push((x + r * Math.cos(a)).toFixed(1) + "px " + (y + r * Math.sin(a)).toFixed(1) + "px");
    }
    return "polygon(" + points.join(",") + ")";
  }

  function change() {
    if (busy) return;
    var dark = !isDark();
    keep("gp-prep-theme", dark ? "dark" : "light");
    if (!document.startViewTransition || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return set(dark);

    var box = button.getBoundingClientRect(), x = box.left + box.width / 2, y = box.top + box.height / 2;
    var far = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y)) * 1.2; // past the farthest corner
    var frames = [];
    for (var i = 0; i <= 12; i++) {
      var t = i / 12;
      frames.push(outline(x, y, far * t * t * (3 - 2 * t), t)); // starts gently, then slows as it reaches the edges
    }
    busy = true;
    root.classList.add("painting");
    var view = document.startViewTransition(function () { set(dark); });
    view.ready.then(function () {
      root.animate({ clipPath: frames }, { duration: 950, pseudoElement: "::view-transition-new(root)", fill: "forwards" });
    }).catch(function () { /* skipped by the browser: the theme has still changed */ });
    view.finished.finally(function () {
      root.classList.remove("painting");
      busy = false;
    });
  }

  set(isDark());
  button.addEventListener("click", change);
  // keep other open tabs the same
  window.addEventListener("storage", function (e) { if (e.key === "gp-prep-theme") set(e.newValue === "dark"); });
})();

// ---- Search: opens with the button, Ctrl K or / ----
(function () {
  var dialog = document.querySelector(".search");
  if (!dialog) return;
  var input = dialog.querySelector("input"), list = dialog.querySelector("ul"), none = dialog.querySelector(".search-none");
  var items = null, at = 0;

  function say(text) { none.textContent = text; none.hidden = !text; }

  function mark(i) {
    var rows = list.children;
    if (!rows.length) return input.removeAttribute("aria-activedescendant");
    at = (i + rows.length) % rows.length;
    Array.from(rows).forEach(function (row, k) { row.setAttribute("aria-selected", String(k === at)); });
    input.setAttribute("aria-activedescendant", rows[at].id);
    rows[at].scrollIntoView({ block: "nearest" });
  }

  function find() {
    if (!items) return;
    var words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
    var found = items.map(function (item) {
      var name = item.name.toLowerCase(), all = name + " " + item.detail.toLowerCase();
      if (!words.every(function (w) { return all.includes(w); })) return null;
      // best first: ready to open, then names that start with the search, then names that contain it
      var score = (item.ready ? 4 : 0) + (words.length && name.startsWith(words[0]) ? 2 : 0) + (words.length && name.includes(words[0]) ? 1 : 0);
      return { item: item, score: score };
    }).filter(Boolean).sort(function (a, b) { return b.score - a.score; });
    if (!words.length) found = found.filter(function (f) { return f.item.ready && f.item.kind !== "Subject"; });
    list.replaceChildren.apply(list, found.slice(0, 30).map(function (f, i) {
      var li = document.createElement("li"), a = document.createElement("a");
      li.id = "found-" + i;
      li.setAttribute("role", "option");
      li.className = f.item.ready ? "" : "later";
      a.href = f.item.url;
      a.tabIndex = -1;
      ["strong", "span", "em"].forEach(function (tag, k) {
        var part = document.createElement(tag);
        part.textContent = [f.item.name, f.item.detail, f.item.kind][k];
        a.appendChild(part);
      });
      li.appendChild(a);
      return li;
    }));
    say(found.length ? "" : "No topic or note matches “" + input.value + "”. Try a shorter word.");
    list.scrollTop = 0;
    mark(0);
  }

  function open() {
    if (dialog.open) return;
    dialog.showModal();
    input.select();
    if (items) return find();
    say("Loading topics");
    fetch("/api/search").then(function (r) {
      if (!r.ok) throw new Error(r.status);
      return r.json();
    }).then(function (data) { items = data; find(); })
      .catch(function () { say("Search is not available right now. Please reload the page."); });
  }

  document.querySelector(".search-btn").addEventListener("click", open);
  dialog.querySelector(".search-close").addEventListener("click", function () { dialog.close(); });
  dialog.addEventListener("click", function (e) {
    if (e.target === dialog || e.target.closest("a")) dialog.close(); // the dark area around it, or a result
  });
  input.addEventListener("input", find);
  list.addEventListener("pointermove", function (e) {
    var row = e.target.closest("li");
    if (row && row.getAttribute("aria-selected") !== "true") mark(Array.from(list.children).indexOf(row));
  });
  input.addEventListener("keydown", function (e) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); mark(at + (e.key === "ArrowDown" ? 1 : -1)); }
    if (e.key === "Enter" && list.children.length) { e.preventDefault(); list.children[at].querySelector("a").click(); }
  });
  document.addEventListener("keydown", function (e) {
    var typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) && e.target.type !== "radio" && e.target.type !== "checkbox";
    if ((e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !typing)) { e.preventDefault(); open(); }
  });
})();

// ---- Open the subject named in the address, for example /dashboard#neurology ----
function openFromLink() {
  var target = document.getElementById(location.hash.slice(1));
  if (!target || target.tagName !== "DETAILS") return;
  target.open = true;
  target.scrollIntoView({ block: "start" });
}
openFromLink();
window.addEventListener("hashchange", openFromLink);

// ---- AKT, KFP or Both. The choice is kept in this browser, so it is made only once ----
var EXAM_KEY = "gp-prep-exam";
var examButtons = document.querySelectorAll(".exam-switch button");

function showExam(exam) {
  examButtons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.exam === exam)); });
  document.querySelectorAll("[data-url]").forEach(function (link) {
    var n = Number(link.dataset[exam]), any = Number(link.dataset.both);
    var kind = exam === "both" ? " question" : " " + exam.toUpperCase() + " question";
    link.classList.toggle("is-soon", !n);
    if (n) link.href = link.dataset.url + exam + link.dataset.query;
    else link.removeAttribute("href");
    link.querySelector(".link-count").textContent = n ? n + kind + (n === 1 ? "" : "s") : any ? "No" + kind + "s yet" : "Coming soon";
  });
}

if (examButtons.length) {
  examButtons.forEach(function (b) {
    b.addEventListener("click", function () {
      keep(EXAM_KEY, b.dataset.exam);
      showExam(b.dataset.exam);
    });
  });
  // pageshow also runs when the browser's Back button restores this page
  window.addEventListener("pageshow", function () {
    var exam = kept(EXAM_KEY);
    showExam(["akt", "kfp", "both"].includes(exam) ? exam : "akt");
  });
}
var practicePage = document.querySelector("[data-current-exam]");
if (practicePage) keep(EXAM_KEY, practicePage.dataset.currentExam);

// ---- Close the credits box and the student menu when clicking outside them or pressing Escape ----
document.querySelectorAll(".header-actions details").forEach(function (box) {
  document.addEventListener("click", function (e) { if (!box.contains(e.target)) box.open = false; });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") box.open = false; });
});

// ---- Credits: a pop-up shows the price before a quiz starts, then the counter in the header counts down ----
(function () {
  var dialog = document.querySelector(".start"), KEY = "gp-prep-credits";
  function seen() { try { return sessionStorage.getItem(KEY); } catch (e) { return null; } }
  function remember(n) { try { sessionStorage.setItem(KEY, n); } catch (e) { /* storage blocked: no counting */ } }
  if (!dialog) return remember(0); // logged out, so the next login counts up from nothing

  var counter = document.querySelector(".credits"), number = counter.querySelector(".credits-left");
  var now = Number(number.textContent), before = seen();
  remember(now);
  if (before !== null && Number(before) !== now && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    var from = Number(before), begin = null, change = document.createElement("i");
    change.setAttribute("aria-hidden", "true");
    change.textContent = (now > from ? "+" : "\u2212") + Math.abs(now - from);
    number.textContent = from;
    setTimeout(function () {
      counter.classList.add("changed", now > from ? "more" : "less");
      counter.querySelector("summary").appendChild(change); // the rest of the box is hidden while it is closed
      requestAnimationFrame(function tick(t) {
        begin = begin || t;
        var p = Math.min(1, (t - begin) / 700);
        number.textContent = Math.round(from + (now - from) * p);
        if (p < 1) requestAnimationFrame(tick);
      });
      setTimeout(function () { counter.classList.remove("changed"); change.remove(); }, 1900);
    }, 350);
  }
  // the browser's Back button can bring back an older page: show today's number and close the pop-up
  window.addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    number.textContent = seen() || now;
    dialog.close();
  });

  var loading = false;
  document.addEventListener("click", function (e) {
    var link = e.target.closest('a[href^="/practice/"]');
    if (!link || e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    if (loading) return;
    loading = true;
    var go = link.href;
    fetch(go).then(function (r) { return r.text(); }).then(function (html) {
      // the quiz page itself says what it costs, so take that part of it
      var box = new DOMParser().parseFromString(html, "text/html").querySelector(".start-box");
      if (!box) return location.assign(go); // nothing to pay for here
      dialog.replaceChildren(document.importNode(box, true));
      dialog.showModal();
    }).catch(function () { location.assign(go); }).finally(function () { loading = false; });
  });
  dialog.addEventListener("click", function (e) {
    if (e.target !== dialog && !e.target.closest(".start-close")) return;
    e.preventDefault();
    dialog.close();
  });
  // one click, one payment
  document.addEventListener("submit", function (e) {
    var button = e.target.closest(".start-box") && e.target.querySelector("button");
    if (button) button.disabled = true;
  });
})();

// ---- Login page: show the password, warn about Caps Lock, show that the button worked ----
var loginForm = document.querySelector(".login-form");
if (loginForm) {
  var password = document.getElementById("password"), showPassword = loginForm.querySelector(".show-password");
  showPassword.hidden = false;
  showPassword.addEventListener("click", function () {
    var show = password.type === "password";
    password.type = show ? "text" : "password";
    showPassword.textContent = show ? "Hide" : "Show";
  });
  ["keydown", "keyup"].forEach(function (type) {
    password.addEventListener(type, function (e) {
      if (e.getModifierState) loginForm.querySelector(".caps").hidden = !e.getModifierState("CapsLock");
    });
  });
  var submit = loginForm.querySelector(".btn-primary");
  loginForm.addEventListener("submit", function () { submit.classList.add("is-busy"); submit.textContent = "Logging in"; });
  window.addEventListener("pageshow", function () { submit.classList.remove("is-busy"); submit.textContent = "Log in"; });
}

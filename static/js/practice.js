// Practice page: choose answers, check them with the server, show the solution, then a quiz summary.
(function () {
  var page = document.querySelector(".practice");
  var quiz = document.querySelector(".quiz");
  if (!quiz) return; // no questions here yet

  var cards = Array.from(document.querySelectorAll(".q"));
  var steps = Array.from(document.querySelectorAll(".steps button"));
  var panel = document.querySelector(".panel");
  var summary = document.querySelector(".summary");
  var state = cards.map(function () { return { ms: 0, result: null, flag: false }; });
  var current = 0;
  var runningSince = null; // the clock runs only while an unanswered question is on screen

  function asTime(s) { return s < 60 ? s + " s" : Math.floor(s / 60) + " min " + (s % 60) + " s"; }
  function asClock(s) { return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); }

  // Where to scroll so that the page title sits just below the fixed header
  function pageTop() { return document.querySelector(".practice-head").getBoundingClientRect().top + window.scrollY - 74; }

  // ---- Clock ----
  function seconds(i) {
    var live = i === current && runningSince ? Date.now() - runningSince : 0;
    return Math.round((state[i].ms + live) / 1000);
  }
  function stopClock() {
    if (runningSince) state[current].ms += Date.now() - runningSince;
    runningSince = null;
  }
  function startClock() {
    if (!runningSince && !document.hidden && !state[current].result && summary.hidden) runningSince = Date.now();
  }
  function showClock() {
    var s = seconds(current), pace = Number(cards[current].dataset.pace);
    panel.querySelector(".clock-time").textContent = asClock(s);
    panel.querySelector(".clock-fill").style.transform = "scaleX(" + Math.min(1, s / pace) + ")";
    panel.querySelector(".clock").classList.toggle("over", s > pace);
    panel.querySelector(".clock-note").textContent = s > pace ? "Past exam time of " + asTime(pace) : "Exam time is about " + asTime(pace);
  }
  document.addEventListener("visibilitychange", function () { if (document.hidden) stopClock(); else startClock(); });
  setInterval(function () { if (runningSince) showClock(); }, 500);

  // Some students find a clock stressful, so it can be hidden. The choice is remembered.
  var toggle = panel.querySelector(".clock-toggle");
  function hideClock(hide) {
    panel.querySelector(".clock").hidden = hide;
    toggle.textContent = hide ? "Show" : "Hide";
    try { localStorage.setItem("gp-prep-clock", hide ? "off" : "on"); } catch (e) { /* storage blocked */ }
  }
  var clockOff = false;
  try { clockOff = localStorage.getItem("gp-prep-clock") === "off"; } catch (e) { /* storage blocked */ }
  if (clockOff) hideClock(true);
  toggle.addEventListener("click", function () { hideClock(!panel.querySelector(".clock").hidden); });

  // ---- Moving between questions ----
  function nextOpen() {
    for (var k = 1; k < cards.length; k++) {
      var i = (current + k) % cards.length;
      if (!state[i].result) return i;
    }
    return -1;
  }

  function open(i, scroll) {
    stopClock();
    current = i;
    summary.hidden = true;
    quiz.hidden = false;
    cards.forEach(function (c, k) { c.hidden = k !== i; });
    quiz.classList.toggle("solved", !!state[i].result);
    panel.querySelectorAll(".panel-help").forEach(function (h) { h.hidden = h.dataset.for !== cards[i].dataset.exam; });
    showSteps();
    startClock();
    showClock();
    if (scroll) window.scrollTo({ top: pageTop(), behavior: "smooth" });
  }

  function showSteps() {
    steps.forEach(function (b, i) {
      var r = state[i].result;
      var look = !r ? "" : r.score === r.outOf ? "right" : r.score ? "part" : "wrong";
      b.className = look + (state[i].flag ? " flagged" : "");
      if (i === current && summary.hidden) b.setAttribute("aria-current", "step");
      else b.removeAttribute("aria-current");
      b.querySelector(".step-state").textContent = (look ? { right: ", correct", part: ", partly correct", wrong: ", incorrect" }[look] : ", not answered") + (state[i].flag ? ", flagged" : "");
    });
    var last = nextOpen() === -1;
    document.querySelectorAll(".q-forward").forEach(function (b) { b.textContent = last ? "Finish quiz" : "Next question"; });
  }

  function forward() {
    var i = nextOpen();
    if (i === -1) finish();
    else open(i, true);
  }

  steps.forEach(function (b, i) { b.addEventListener("click", function () { open(i, true); }); });

  // ---- End of the quiz ----
  function finish() {
    stopClock();
    quiz.hidden = true;
    summary.hidden = false;
    showSteps();
    var marks = 0, right = 0, time = 0;
    var list = summary.querySelector(".summary-list");
    list.replaceChildren();
    state.forEach(function (s, i) {
      marks += s.result.score / s.result.outOf;
      right += s.result.score === s.result.outOf ? 1 : 0;
      time += s.result.seconds;
      var li = document.createElement("li"), name = document.createElement("span"), got = document.createElement("span"), took = document.createElement("span"), btn = document.createElement("button");
      name.className = "sum-name";
      name.textContent = cards[i].dataset.topic + " (" + cards[i].dataset.exam + ")";
      if (s.flag) {
        var flag = document.createElement("span"), said = document.createElement("span");
        flag.className = "sum-flag";
        said.className = "sr";
        said.textContent = "Flagged";
        flag.append(cards[i].querySelector(".q-flag .icon").cloneNode(true), said);
        name.appendChild(flag);
      }
      got.className = "sum-got";
      got.textContent = s.result.score + " of " + s.result.outOf;
      took.className = "sum-took";
      took.textContent = asTime(s.result.seconds);
      btn.type = "button";
      btn.textContent = "Review";
      btn.setAttribute("aria-label", "Review question " + (i + 1));
      btn.addEventListener("click", function () { open(i, true); });
      li.append(name, got, took, btn);
      list.appendChild(li);
    });
    summary.querySelector(".sum-score").textContent = Math.round(100 * marks / state.length) + "%";
    summary.querySelector(".sum-right").textContent = right + " of " + state.length;
    summary.querySelector(".sum-time").textContent = asTime(time);
    window.scrollTo({ top: pageTop(), behavior: "smooth" });
    summary.focus({ preventScroll: true });
  }

  // ---- Highlight the clues inside the case, numbered to match the list ----
  function markClues(stems, clues) {
    clues.forEach(function (clue, n) {
      stems.forEach(function (p) {
        Array.from(p.childNodes).forEach(function (node) {
          if (node.nodeType !== 3) return;
          var at = node.data.indexOf(clue);
          if (at < 0) return;
          var rest = node.splitText(at);
          rest.splitText(clue.length);
          var mark = document.createElement("mark"), no = document.createElement("sup");
          no.textContent = n + 1;
          mark.append(rest.data, no);
          mark.style.setProperty("--n", n);
          rest.replaceWith(mark);
        });
      });
    });
  }

  // After answering, the shorter side stays on screen while the longer side scrolls.
  // A side taller than the window sticks once its bottom edge is visible.
  var sides = document.querySelectorAll(".q-card, .q-solution");
  function setStick() {
    sides.forEach(function (el) {
      if (el.offsetHeight) el.style.setProperty("--stick", Math.min(92, window.innerHeight - el.offsetHeight - 24) + "px");
    });
  }
  var watcher = new ResizeObserver(setStick);
  sides.forEach(function (el) { watcher.observe(el); });
  window.addEventListener("resize", setStick);

  // ---- One question ----
  cards.forEach(function (card, index) {
    var need = Number(card.dataset.select);
    var inputs = Array.from(card.querySelectorAll("input"));
    var status = card.querySelector(".q-status");
    var checkBtn = card.querySelector(".q-check");
    var actions = card.querySelector(".q-actions");
    var solution = card.querySelector(".q-solution");
    var stems = Array.from(card.querySelectorAll(".q-stem"));
    var plain = stems.map(function (p) { return p.textContent; });

    function chosen() {
      return inputs.filter(function (i) { return i.checked; }).map(function (i) { return i.value; });
    }

    function refresh() {
      var n = chosen().length;
      if (need > 1) {
        status.textContent = n + " of " + need + " selected";
        // once enough are picked, the rest are locked until one is unticked
        inputs.forEach(function (i) { i.disabled = n >= need && !i.checked; });
      } else {
        status.textContent = n ? "1 selected" : "Choose one answer";
      }
      checkBtn.disabled = n !== need;
    }

    function show(data, took) {
      var picked = chosen();
      state[index].result = { score: data.score, outOf: data.out_of, seconds: took };
      inputs.forEach(function (input) {
        var row = input.closest(".q-option");
        var right = data.correct.includes(input.value), mine = picked.includes(input.value);
        input.disabled = true;
        row.classList.add("done");
        row.classList.toggle("right", right);
        row.classList.toggle("wrong", mine && !right);
        row.querySelector(".q-mark").textContent = right ? (mine ? "Correct, your answer" : need > 1 ? "Correct, you missed this" : "Correct answer") : mine ? "Incorrect, your answer" : "";
        var why = row.querySelector(".q-why"), lead = document.createElement("b");
        lead.textContent = right ? "Why it is right: " : "Why not: ";
        why.replaceChildren(lead, data.explanations[input.value] || "");
        why.hidden = false;
      });
      markClues(stems, data.clues);

      var full = data.score === data.out_of, pace = Number(card.dataset.pace);
      var score = card.querySelector(".q-score");
      card.querySelector(".score").className = "score " + (full ? "good" : data.score ? "part" : "bad");
      score.querySelector(".score-tick").style.display = full ? "" : "none";
      score.querySelector("span").textContent = need === 1 ? (full ? "Correct" : "Not this time") : data.score + " of " + data.out_of + " key answers";
      card.querySelector(".q-time").textContent = "You took " + asTime(took) + ". Exam time is about " + asTime(pace) + ".";
      // data.solution is our own template, filled in and escaped by the server
      card.querySelector(".q-full").innerHTML = data.solution;
      actions.hidden = true;
      solution.hidden = false;
      quiz.classList.add("solved");
      showSteps();
      card.querySelector(".score").focus({ preventScroll: true });
      // side by side on wide screens, so go to the top; on phones go to the score below the options
      var wide = window.matchMedia("(min-width: 1025px)").matches;
      window.scrollTo({ top: wide ? pageTop() : solution.getBoundingClientRect().top + window.scrollY - 84, behavior: "smooth" });
    }

    inputs.forEach(function (i) { i.addEventListener("change", refresh); });

    checkBtn.addEventListener("click", function () {
      stopClock();
      checkBtn.disabled = true;
      var took = seconds(index);
      fetch("/practice/check", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question_id: card.dataset.id, selected: chosen(), quiz_id: page.dataset.quiz, seconds: took })
      })
        .then(function (r) {
          if (r.status === 401) location.href = "/login?next=" + encodeURIComponent(location.pathname + location.search);
          if (!r.ok) throw new Error(r.status);
          return r.json();
        })
        .then(function (data) { show(data, took); })
        .catch(function () {
          status.textContent = "Could not check your answer. Please try again.";
          checkBtn.disabled = false;
          startClock();
        });
    });

    card.querySelector(".q-retry").addEventListener("click", function () {
      inputs.forEach(function (i) {
        i.checked = false;
        i.disabled = false;
        var row = i.closest(".q-option");
        row.classList.remove("done", "right", "wrong");
        row.querySelector(".q-mark").textContent = "";
        row.querySelector(".q-why").hidden = true;
      });
      stems.forEach(function (p, k) { p.textContent = plain[k]; });
      state[index].ms = 0;
      state[index].result = null;
      solution.hidden = true;
      actions.hidden = false;
      refresh();
      open(index, true);
    });

    var flagBtn = card.querySelector(".q-flag");
    if (flagBtn) flagBtn.addEventListener("click", function () {
      state[index].flag = !state[index].flag;
      flagBtn.setAttribute("aria-pressed", String(state[index].flag));
      flagBtn.querySelector("span").textContent = state[index].flag ? "Flagged" : "Flag";
      showSteps();
    });

    card.querySelectorAll(".q-forward").forEach(function (b) { b.addEventListener("click", forward); });
    refresh(); // browsers can restore ticked boxes after a page reload
  });

  // ---- Keyboard: a letter chooses an option, Enter checks the answer and then moves on ----
  document.addEventListener("keydown", function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey || e.repeat || quiz.hidden || document.querySelector("dialog[open]") || e.target.closest('#david-toggle')) return;
    var card = cards[current];
    if (e.key === "Enter") {
      if (/^(BUTTON|A|SUMMARY)$/.test(e.target.tagName)) return; // Enter already presses these
      var next = state[current].result ? card.querySelector(".score .q-forward") : card.querySelector(".q-check:not(:disabled)");
      if (next) { e.preventDefault(); next.click(); }
    } else if (/^[a-z]$/i.test(e.key) && !state[current].result) {
      var option = card.querySelector('input[value="' + e.key.toUpperCase() + '"]');
      if (option && !option.disabled) option.click();
    }
  });

  open(0, false);
})();

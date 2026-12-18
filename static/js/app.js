// Open the subject named in the URL, e.g. /dashboard#neurology
function openFromLink() {
  var target = document.getElementById(location.hash.slice(1));
  if (target && target.tagName === "DETAILS") target.open = true;
}
openFromLink();
window.addEventListener("hashchange", openFromLink);

// AKT / KFP / Both switch. The choice is kept in this browser, so it is made only once.
var EXAM_KEY = "gp-prep-exam";
var examButtons = document.querySelectorAll(".exam-switch button");

function saveExam(exam) {
  try { localStorage.setItem(EXAM_KEY, exam); } catch (e) { /* storage blocked: the switch still works */ }
}

function savedExam() {
  try { return localStorage.getItem(EXAM_KEY); } catch (e) { return null; }
}

function showExam(exam) {
  examButtons.forEach(function (b) {
    var on = b.dataset.exam === exam;
    b.setAttribute("aria-pressed", String(on));
    if (on) document.querySelector(".exam-hint").textContent = b.dataset.hint;
  });
  document.querySelectorAll("a[data-url]").forEach(function (link) {
    var n = Number(link.dataset[exam]);
    var label = exam === "both" ? " question" : " " + exam.toUpperCase() + " question";
    link.classList.toggle("is-soon", !n);
    if (n) link.href = link.dataset.url + exam + link.dataset.query;
    else link.removeAttribute("href");
    link.querySelector(".link-count").textContent = n ? n + label + (n === 1 ? "" : "s") : "Coming soon";
  });
}

if (examButtons.length) {
  examButtons.forEach(function (b) {
    b.addEventListener("click", function () {
      saveExam(b.dataset.exam);
      showExam(b.dataset.exam);
    });
  });
  // pageshow also runs when the browser's Back button restores this page
  window.addEventListener("pageshow", function () {
    var exam = savedExam();
    showExam(["akt", "kfp", "both"].includes(exam) ? exam : "akt");
  });
}

var practicePage = document.querySelector("[data-current-exam]");
if (practicePage) saveExam(practicePage.dataset.currentExam);

// Close the student menu when clicking outside it or pressing Escape
var me = document.querySelector(".me");
if (me) {
  document.addEventListener("click", function (e) { if (!me.contains(e.target)) me.open = false; });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") me.open = false; });
}

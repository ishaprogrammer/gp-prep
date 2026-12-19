// One study note: reading line at the top, the part on screen, and "mark as read".
(function () {
  var note = document.querySelector("[data-note]");
  var line = document.querySelector(".read-line span");
  var links = Array.from(document.querySelectorAll(".note-side ol a"));
  var parts = links.map(function (a) { return document.getElementById(a.hash.slice(1)); });

  function follow() {
    var end = document.querySelector(".note-next").getBoundingClientRect().bottom + scrollY - innerHeight;
    line.style.transform = "scaleX(" + (end > 0 ? Math.min(1, scrollY / end) : 1) + ")";
    var now = 0;
    parts.forEach(function (p, i) { if (p.getBoundingClientRect().top < innerHeight * 0.35) now = i; });
    if (scrollY > 0 && scrollY + innerHeight >= document.documentElement.scrollHeight - 4) now = parts.length - 1;
    links.forEach(function (a, i) {
      if (i === now) a.setAttribute("aria-current", "true");
      else a.removeAttribute("aria-current");
    });
  }
  addEventListener("scroll", follow, { passive: true });
  addEventListener("resize", follow);
  follow();

  var button = document.querySelector(".mark-read"), text = button.querySelector("span");
  button.addEventListener("click", function () {
    var done = button.getAttribute("aria-pressed") !== "true";
    fetch(note.dataset.note + "/read?done=" + done, { method: "POST" }).then(function (r) {
      if (!r.ok) throw new Error(r.status);
      button.setAttribute("aria-pressed", String(done));
      text.textContent = done ? "Read" : "Mark as read";
    }).catch(function () { text.textContent = "Could not save. Try again"; });
  });
})();

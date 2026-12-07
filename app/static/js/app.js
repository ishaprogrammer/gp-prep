// Expand / collapse all subjects. Topic buttons are display-only for now.
document.querySelectorAll("[data-action]").forEach(function (btn) {
  btn.addEventListener("click", function () {
    var open = btn.dataset.action === "expand";
    document.querySelectorAll("details.subject").forEach(function (d) {
      d.open = open;
    });
  });
});

// Open the subject named in the URL, e.g. /#neurology
if (location.hash) {
  var target = document.getElementById(location.hash.slice(1));
  if (target && target.tagName === "DETAILS") target.open = true;
}

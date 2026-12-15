// The A to Z list and the Star systems list: on a phone, fold each group
// into a heading you tap to open, so the page is a short index instead of
// tens of thousands of pixels of names. Every link is still in the HTML
// (the groups start open), so this only changes what is folded on screen.
(function () {
  var groups = document.querySelectorAll("details.dir-group");
  if (groups.length < 2 || !window.matchMedia("(max-width: 700px)").matches) return;

  // Open the group the address points at (#names-kepler, #planets-3...),
  // or the group that holds it, and fold the rest.
  function openTarget() {
    var target = location.hash && document.getElementById(location.hash.slice(1));
    var holder = target && target.closest("details.dir-group");
    if (holder) { holder.open = true; }
    return holder;
  }
  var holder = null;
  groups.forEach(function (group) {
    // Small groups (a few names) stay open: folding them saves nothing.
    if (group.querySelectorAll("li").length > 12) group.open = false;
  });
  holder = openTarget();
  if (holder) holder.scrollIntoView();
  window.addEventListener("hashchange", openTarget);
})();

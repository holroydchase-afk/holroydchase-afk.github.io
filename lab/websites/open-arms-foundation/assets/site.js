(function () {
  // Mobile menu
  var toggle = document.getElementById("nav-toggle");
  var nav = document.getElementById("site-nav");
  if (toggle && nav) {
    toggle.addEventListener("click", function () {
      var open = nav.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  var year = document.getElementById("year");
  if (year) year.textContent = new Date().getFullYear();

  // Photos: show a labeled tile if a photo can't load.
  document.querySelectorAll(".photo__frame img").forEach(function (img) {
    var frame = img.parentNode;
    function missing() { frame.classList.add("is-missing"); }
    img.addEventListener("error", missing);
    if (img.complete && img.naturalWidth === 0 && img.currentSrc) missing();
  });

  // Contact form: preselect topic from ?topic=, then open the visitor's email app with the message filled in.
})();

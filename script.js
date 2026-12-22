(function () {
  "use strict";

  var yearEl = document.getElementById("year");
  if (yearEl) yearEl.textContent = new Date().getFullYear();

  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Gentle fade-up for headings and blocks as they scroll into view.
  var revealTargets = document.querySelectorAll(".section > h2, .section > .intro, .scroller, .totals-grid, .split, .steps, .about-lead, .about-copy, .note .wrap");
  if (!reduceMotion && "IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          io.unobserve(entry.target);
        }
      });
    }, { rootMargin: "0px 0px -8% 0px" });
    Array.prototype.forEach.call(revealTargets, function (el) {
      el.classList.add("reveal");
      io.observe(el);
    });
  }

  // Horizontal scrollers with round arrow buttons.
  Array.prototype.forEach.call(document.querySelectorAll("[data-scroller]"), function (scroller) {
    var track = scroller.querySelector(".track");
    var back = scroller.querySelector(".arrow.is-back");
    var next = scroller.querySelector(".arrow:not(.is-back)");
    if (!track) return;

    function step() {
      var slide = track.querySelector(".slide");
      return slide ? slide.getBoundingClientRect().width + 16 : 300;
    }

    function update() {
      var max = track.scrollWidth - track.clientWidth - 2;
      if (back) back.hidden = track.scrollLeft <= 2;
      if (next) next.hidden = track.scrollLeft >= max;
    }

    [back, next].forEach(function (btn) {
      if (!btn) return;
      btn.addEventListener("click", function () {
        track.scrollBy({ left: step() * Number(btn.getAttribute("data-dir")), behavior: reduceMotion ? "auto" : "smooth" });
      });
    });

    track.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    update();
  });

  // Demo video modal (AI calling agent)
  var modal = document.getElementById("demo-modal");
  var video = document.getElementById("demo-video");
  var closeBtn = document.getElementById("demo-close");
  var backdrop = document.getElementById("demo-backdrop");
  var openers = document.querySelectorAll("#demo-open, [data-demo]");
  var lastFocused = null;

  function openDemo() {
    lastFocused = document.activeElement;
    modal.hidden = false;
    document.body.style.overflow = "hidden";
    if (closeBtn) closeBtn.focus();
    video.play().catch(function () {});
  }

  function closeDemo() {
    modal.hidden = true;
    document.body.style.overflow = "";
    video.pause();
    if (lastFocused) lastFocused.focus();
  }

  if (modal && video) {
    Array.prototype.forEach.call(openers, function (btn) { btn.addEventListener("click", openDemo); });
    if (closeBtn) closeBtn.addEventListener("click", closeDemo);
    if (backdrop) backdrop.addEventListener("click", closeDemo);
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !modal.hidden) closeDemo();
    });
  }
})();

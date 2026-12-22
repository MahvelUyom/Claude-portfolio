(function () {
  "use strict";

  var yearEl = document.getElementById("year");
  if (yearEl) yearEl.textContent = new Date().getFullYear();

  // Dark mode toggle (initial theme is set in <head> to avoid a flash).
  var root = document.documentElement;
  var toggle = document.getElementById("theme-toggle");
  function syncToggle() {
    var dark = root.getAttribute("data-theme") === "dark";
    if (toggle) {
      toggle.setAttribute("aria-pressed", dark ? "true" : "false");
      toggle.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
    }
  }
  if (toggle) {
    toggle.addEventListener("click", function () {
      var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem("theme", next); } catch (e) {}
      syncToggle();
    });
  }
  syncToggle();

  // Mobile menu
  var menuBtn = document.getElementById("menu-toggle");
  var nav = document.getElementById("site-nav");
  function setMenu(open) {
    if (!menuBtn || !nav) return;
    nav.classList.toggle("is-open", open);
    menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
    menuBtn.setAttribute("aria-label", open ? "Close menu" : "Open menu");
  }
  if (menuBtn && nav) {
    menuBtn.addEventListener("click", function () { setMenu(!nav.classList.contains("is-open")); });
    Array.prototype.forEach.call(nav.querySelectorAll("a"), function (a) { a.addEventListener("click", function () { setMenu(false); }); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") setMenu(false); });
    window.addEventListener("resize", function () { if (window.innerWidth > 720) setMenu(false); });
  }

  // Scale each live desktop preview to fit its browser frame.
  function fitPreviews() {
    Array.prototype.forEach.call(document.querySelectorAll(".browser-view"), function (view) {
      view.style.setProperty("--s", (view.clientWidth / 1280).toFixed(4));
    });
  }
  fitPreviews();
  window.addEventListener("resize", fitPreviews);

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

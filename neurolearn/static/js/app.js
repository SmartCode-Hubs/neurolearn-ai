/* NeuroLearn AI - UI behaviour (no inline scripts: the site runs under a strict CSP) */
(function () {
  "use strict";
  function applyDataStyles() {
    document.querySelectorAll("[data-width]").forEach(function (el) {
      var v = Math.max(0, Math.min(100, parseFloat(el.getAttribute("data-width")) || 0));
      requestAnimationFrame(function () { el.style.width = v + "%"; });
    });
    document.querySelectorAll("[data-pct]").forEach(function (el) {
      var v = Math.max(0, Math.min(100, parseFloat(el.getAttribute("data-pct")) || 0));
      el.style.setProperty("--pct", v);
    });
  }

  function initQuiz() {
    var form = document.getElementById("quiz-form");
    if (!form) return;
    var total = parseInt(form.getAttribute("data-total"), 10) || 0;
    var counter = document.getElementById("answered-count");
    var bar = document.getElementById("quiz-progress");
    var submit = document.getElementById("quiz-submit");
    function refresh() {
      var answered = 0;
      form.querySelectorAll(".q-card").forEach(function (card) {
        var checked = card.querySelector("input[type=radio]:checked");
        card.querySelectorAll(".opt").forEach(function (o) { o.classList.remove("selected"); });
        if (checked) { answered++; checked.closest(".opt").classList.add("selected"); }
      });
      if (counter) counter.textContent = answered + " of " + total + " answered";
      if (bar) bar.style.width = (total ? (answered / total) * 100 : 0) + "%";
      if (submit) submit.disabled = answered < total;
    }
    form.addEventListener("change", refresh);
    refresh();
  }

  function initMisc() {
    document.querySelectorAll("[data-toggle-password]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var input = document.getElementById(btn.getAttribute("data-toggle-password"));
        if (!input) return;
        var show = input.type === "password";
        input.type = show ? "text" : "password";
        btn.textContent = show ? "Hide" : "Show";
      });
    });
    document.querySelectorAll("form[data-confirm]").forEach(function (f) {
      f.addEventListener("submit", function (e) {
        if (!window.confirm(f.getAttribute("data-confirm"))) e.preventDefault();
      });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    applyDataStyles(); initQuiz(); initMisc();
  });
})();

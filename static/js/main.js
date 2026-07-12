// MarketFlow ERP — shared UI behaviour. Self-hosted (script-src 'self').
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    // Mobile sidebar toggle.
    var toggle = document.querySelector("[data-menu-toggle]");
    var sidebar = document.querySelector(".sidebar");
    if (toggle && sidebar) {
      toggle.addEventListener("click", function () {
        sidebar.classList.toggle("open");
      });
    }

    // Render CSS bars from data-width (avoids inline style attributes / CSP).
    document.querySelectorAll("[data-width]").forEach(function (el) {
      var w = parseFloat(el.getAttribute("data-width"));
      if (!isNaN(w)) {
        el.style.width = Math.max(0, Math.min(100, w)) + "%";
      }
    });

    // Confirmation prompts for destructive/irreversible actions.
    document.querySelectorAll("[data-confirm]").forEach(function (form) {
      form.addEventListener("submit", function (e) {
        if (!window.confirm(form.getAttribute("data-confirm"))) {
          e.preventDefault();
        }
      });
    });

    // Print triggers (e.g. the Z report) — keeps inline JS out of templates.
    document.querySelectorAll("[data-print]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        window.print();
      });
    });
  });
})();

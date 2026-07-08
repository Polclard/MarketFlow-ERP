// MarketFlow ERP — purchase order form. Self-hosted (script-src 'self').
// Show the picture of the chosen product in the first column of each line.
(function () {
  "use strict";

  function syncThumb(select) {
    var row = select.closest("tr");
    if (!row) return;
    var img = row.querySelector(".po-thumb");
    if (!img) return;
    var option = select.options[select.selectedIndex];
    var url = option ? option.getAttribute("data-image") : null;
    if (url) {
      img.src = url;
      img.hidden = false;
    } else {
      img.removeAttribute("src");
      img.hidden = true;
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    var selects = document.querySelectorAll('#po-items select[name$="-product"]');
    selects.forEach(function (select) {
      syncThumb(select);
      select.addEventListener("change", function () { syncThumb(select); });
    });
  });
})();

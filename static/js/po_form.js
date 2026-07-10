// MarketFlow ERP — purchase order form. Self-hosted (script-src 'self').
//
// Two enhancements, both purely presentational (the server still validates the
// posted formset):
//   1. Show the picture of the chosen product in the first column of each line.
//   2. Let the user add as many product lines as they need with the
//      "Add another product" button, and remove a line they no longer want.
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

  // Remove a line. A saved item (with a DELETE checkbox) is flagged for deletion
  // and hidden so it is dropped on save; a brand-new row is flagged the same way
  // so the formset ignores it — no re-indexing of the remaining rows needed.
  function removeRow(row) {
    var del = row.querySelector('input[type="checkbox"][name$="-DELETE"]');
    if (del) {
      del.checked = true;
      row.hidden = true;
      var product = row.querySelector('select[name$="-product"]');
      if (product) product.value = "";
    } else {
      row.parentNode.removeChild(row);
    }
  }

  function wireRow(row) {
    var select = row.querySelector('select[name$="-product"]');
    if (select) {
      syncThumb(select);
      select.addEventListener("change", function () { syncThumb(select); });
    }
    var remove = row.querySelector(".js-remove-row");
    if (remove) {
      remove.addEventListener("click", function () { removeRow(row); });
    }
  }

  function addRow() {
    var template = document.getElementById("po-empty-form");
    var tbody = document.querySelector("#po-items tbody");
    var totalInput = document.querySelector('input[name$="-TOTAL_FORMS"]');
    if (!template || !tbody || !totalInput) return;

    var index = parseInt(totalInput.value, 10) || 0;
    var html = template.innerHTML.replace(/__prefix__/g, String(index));

    var holder = document.createElement("tbody");
    holder.innerHTML = html.trim();
    var row = holder.querySelector("tr");
    if (!row) return;

    tbody.appendChild(row);
    totalInput.value = index + 1;

    if (window.MarketFlowAutocomplete) {
      window.MarketFlowAutocomplete.enhanceWithin(row);
    }
    wireRow(row);

    var input = row.querySelector(".ac-input") || row.querySelector('select[name$="-product"]');
    if (input && input.focus) input.focus();
  }

  document.addEventListener("DOMContentLoaded", function () {
    var rows = document.querySelectorAll("#po-items tbody tr");
    rows.forEach(function (row) { wireRow(row); });

    var addBtn = document.getElementById("po-add-row");
    if (addBtn) addBtn.addEventListener("click", addRow);
  });
})();

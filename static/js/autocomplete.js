// MarketFlow ERP — generic search-as-you-type combo box. Self-hosted (script-src 'self').
//
// Enhances any <select class="js-autocomplete"> whose data-autocomplete-url
// points at a JSON endpoint returning { results: [ { id, text, image? } ] }.
// The <select> only ever renders its currently-selected option, so a form with
// thousands of products/customers stays small; matches are fetched on demand.
//
// Security note: the enhancement is purely presentational. The real value is
// submitted by the native <select>, and the server validates it against the
// field's full queryset — trimming the rendered options changes nothing there.
(function () {
  "use strict";

  function enhance(select) {
    if (select.dataset.acReady === "1") return;
    var url = select.getAttribute("data-autocomplete-url");
    if (!url) return;
    select.dataset.acReady = "1";

    var placeholder = select.getAttribute("data-placeholder") || "";
    var emptyText = select.getAttribute("data-empty") || "";

    var wrap = document.createElement("div");
    wrap.className = "ac-wrap";
    select.parentNode.insertBefore(wrap, select);
    wrap.appendChild(select);

    // Keep the <select> (it still submits the value) but hide it. The server
    // still enforces "required", so drop the HTML attribute to avoid the
    // browser refusing to submit a hidden, empty, required control.
    select.classList.add("ac-native");
    select.removeAttribute("required");
    select.setAttribute("tabindex", "-1");
    select.setAttribute("aria-hidden", "true");

    var input = document.createElement("input");
    input.type = "text";
    input.className = "form-input ac-input";
    input.autocomplete = "off";
    input.placeholder = placeholder;
    if (placeholder) input.setAttribute("aria-label", placeholder);
    var current = select.options[select.selectedIndex];
    if (current && current.value) input.value = current.textContent.trim();
    wrap.appendChild(input);

    var results = document.createElement("div");
    results.className = "ac-results";
    results.hidden = true;
    wrap.appendChild(results);

    var timer = null;

    function close() {
      results.hidden = true;
      results.innerHTML = "";
    }

    function pick(item) {
      var value = String(item.id);
      var opt = null;
      for (var i = 0; i < select.options.length; i++) {
        if (select.options[i].value === value) { opt = select.options[i]; break; }
      }
      if (!opt) {
        opt = document.createElement("option");
        opt.value = value;
        select.appendChild(opt);
      }
      opt.textContent = item.text;
      if (item.image) { opt.setAttribute("data-image", item.image); }
      else { opt.removeAttribute("data-image"); }
      select.value = value;
      input.value = item.text;
      close();
      // Let other scripts (e.g. the PO thumbnail sync) react.
      select.dispatchEvent(new Event("change", { bubbles: true }));
    }

    function draw(items) {
      results.innerHTML = "";
      if (!items || !items.length) {
        if (emptyText && input.value.trim()) {
          var none = document.createElement("div");
          none.className = "ac-empty";
          none.textContent = emptyText;
          results.appendChild(none);
          results.hidden = false;
        } else {
          close();
        }
        return;
      }
      items.forEach(function (item) {
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "ac-item";
        btn.textContent = item.text;
        // mousedown fires before the input's blur, so the pick registers.
        btn.addEventListener("mousedown", function (e) { e.preventDefault(); pick(item); });
        results.appendChild(btn);
      });
      results.hidden = false;
    }

    function query(term) {
      fetch(url + "?q=" + encodeURIComponent(term), {
        headers: { "X-Requested-With": "XMLHttpRequest" },
      })
        .then(function (r) { return r.json(); })
        .then(function (d) { draw(d.results || []); })
        .catch(function () { close(); });
    }

    input.addEventListener("input", function () {
      // Editing invalidates the previous choice until a new one is picked.
      select.value = "";
      var term = input.value.trim();
      clearTimeout(timer);
      if (!term) { close(); return; }
      timer = setTimeout(function () { query(term); }, 200);
    });

    input.addEventListener("blur", function () {
      setTimeout(close, 150);
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    var selects = document.querySelectorAll("select.js-autocomplete");
    for (var i = 0; i < selects.length; i++) enhance(selects[i]);
  });

  // Exposed so scripts that inject new rows (e.g. the purchase-order form's
  // "Add another product" button) can enhance freshly-added selects.
  window.MarketFlowAutocomplete = {
    enhance: enhance,
    enhanceWithin: function (root) {
      if (!root) return;
      var selects = root.querySelectorAll("select.js-autocomplete");
      for (var i = 0; i < selects.length; i++) enhance(selects[i]);
    },
  };
})();

// MarketFlow ERP — Point of Sale. Self-hosted (script-src 'self').
//
// Security note: the browser only ever sends {product_id, quantity} pairs to
// the server. All prices, taxes and totals are recomputed authoritatively on
// the server at checkout, so tampering with client-side prices has no effect.
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    var root = document.getElementById("pos");
    if (!root) return;

    var searchUrl = root.getAttribute("data-search-url");
    var currencySymbol = root.getAttribute("data-currency-symbol") || "$";
    var currencyAfter = root.getAttribute("data-currency-after") === "1";

    // Translated UI strings supplied by the server (see POSView). Falls back to
    // English so the POS keeps working even if the block is missing.
    var i18n = { add: "Add", remove: "Remove", noMatches: "No matching products.",
      searchFailed: "Search failed. Try again.", outOfStock: "{name} is out of stock.",
      onlyOf: "Only {qty} of {name} in stock.", only: "Only {qty} in stock.",
      addFirst: "Add at least one product before completing the sale.",
      inStock: "in stock" };
    var i18nEl = document.getElementById("pos-i18n");
    if (i18nEl) {
      try { i18n = JSON.parse(i18nEl.textContent); } catch (e) { /* keep defaults */ }
    }

    function t(key, vars) {
      var s = i18n[key] || key;
      if (vars) {
        Object.keys(vars).forEach(function (k) {
          s = s.replace("{" + k + "}", vars[k]);
        });
      }
      return s;
    }

    var searchInput = document.getElementById("pos-search");
    var resultsBox = document.getElementById("pos-results");
    var cartBox = document.getElementById("pos-cart");
    var cartEmpty = document.getElementById("cart-empty");
    var cartData = document.getElementById("cart-data");
    var checkoutBtn = document.getElementById("checkout-btn");
    var discountPercentInput = document.getElementById("id_discount_percent");
    var discountInput = document.getElementById("id_discount_total");
    var tenderedInput = document.getElementById("id_amount_tendered");
    var paymentMethodSelect = document.getElementById("id_payment_method");

    var sumSubtotal = document.getElementById("sum-subtotal");
    var sumTax = document.getElementById("sum-tax");
    var sumDiscount = document.getElementById("sum-discount");
    var sumTotal = document.getElementById("sum-total");
    var sumChange = document.getElementById("sum-change");

    var cart = []; // { id, name, price, tax, stock, qty }
    var searchTimer = null;

    // Discount can be driven either by the percentage box or the amount box.
    // Whichever the cashier typed into last is the "source"; the other is kept
    // derived from it. A percentage source re-derives its amount whenever the
    // cart changes, so the final total always reflects the current sale.
    var discountMode = "percent"; // "percent" | "amount"
    // The tendered amount auto-fills with the total until the cashier types
    // their own figure (e.g. the cash a customer handed over).
    var tenderedDirty = false;

    // Round to 2 decimals the same way the server does (HALF_UP), so the
    // auto-filled tender matches the total the server will compute at checkout.
    function round2(n) {
      return Math.round((Number(n) + Number.EPSILON) * 100) / 100;
    }
    // A plain numeric string for the <input> value (never currency-formatted).
    function amountStr(n) { return round2(n).toFixed(2); }
    // Percentage display, trimmed of trailing zeros ("10", "12.5").
    function pctStr(n) { return String(Math.round(Number(n) * 100) / 100); }
    function isActive(el) { return !!el && el === document.activeElement; }
    // Set a field's value without clobbering it while the cashier is typing
    // into that same field.
    function setFieldValue(el, val) {
      if (el && !isActive(el) && el.value !== val) el.value = val;
    }

    // Format money the same way the server-side `currency` filter does:
    // English → "$1,234.50"; Macedonian → "1.234,50 ден".
    function money(n) {
      var fixed = Number(n).toFixed(2);
      var parts = fixed.split(".");
      if (currencyAfter) {
        parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ".");
        return parts.join(",") + " " + currencySymbol;
      }
      parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
      return currencySymbol + parts.join(".");
    }

    function findItem(id) {
      for (var i = 0; i < cart.length; i++) {
        if (cart[i].id === id) return cart[i];
      }
      return null;
    }

    function addToCart(p) {
      var existing = findItem(p.id);
      var stock = parseFloat(p.stock);
      if (existing) {
        if (existing.qty + 1 > stock) {
          alert(t("onlyOf", { qty: stock, name: p.name }));
          return;
        }
        existing.qty += 1;
      } else {
        if (stock <= 0) {
          alert(t("outOfStock", { name: p.name }));
          return;
        }
        cart.push({
          id: p.id,
          name: p.name,
          price: parseFloat(p.price),
          tax: parseFloat(p.tax_rate),
          stock: stock,
          qty: 1,
        });
      }
      renderCart();
    }

    function removeItem(id) {
      cart = cart.filter(function (i) { return i.id !== id; });
      renderCart();
    }

    function renderCart() {
      cartBox.innerHTML = "";
      if (cart.length === 0) {
        cartEmpty.style.display = "block";
      } else {
        cartEmpty.style.display = "none";
      }

      cart.forEach(function (item) {
        var row = document.createElement("div");
        row.className = "pos-cart-item";

        var name = document.createElement("div");
        name.className = "ci-name";
        name.textContent = item.name;

        var qty = document.createElement("input");
        qty.type = "number";
        qty.min = "0";
        qty.step = "any";
        qty.value = item.qty;
        qty.className = "form-input ci-qty";
        qty.addEventListener("change", function () {
          var v = parseFloat(qty.value);
          if (isNaN(v) || v <= 0) { removeItem(item.id); return; }
          if (v > item.stock) { alert(t("only", { qty: item.stock })); v = item.stock; }
          item.qty = v;
          renderCart();
        });

        var total = document.createElement("div");
        total.className = "ci-total";
        var lineTotal = item.price * item.qty * (1 + item.tax / 100);
        total.textContent = money(lineTotal);

        var remove = document.createElement("button");
        remove.type = "button";
        remove.className = "ci-remove";
        remove.setAttribute("aria-label", t("remove"));
        remove.textContent = "✕";
        remove.addEventListener("click", function () { removeItem(item.id); });

        row.appendChild(name);
        row.appendChild(qty);
        row.appendChild(total);
        row.appendChild(remove);
        cartBox.appendChild(row);
      });

      recompute();
    }

    function recompute() {
      // Mirror the server's per-line rounding so the displayed totals — and the
      // auto-filled tender — match what checkout will compute to the cent.
      var subtotal = 0, tax = 0;
      cart.forEach(function (item) {
        var line = round2(item.price * item.qty);
        subtotal += line;
        tax += round2(line * item.tax / 100);
      });
      subtotal = round2(subtotal);
      tax = round2(tax);
      var gross = round2(subtotal + tax);

      // Keep the discount percentage and amount in sync. The one the cashier
      // typed last drives the other, and a percentage re-derives its amount
      // from the (possibly just-changed) gross.
      var discount, pct;
      if (discountMode === "amount") {
        discount = parseFloat(discountInput && discountInput.value) || 0;
        if (discount < 0) discount = 0;
        if (discount > gross) discount = gross;
        discount = round2(discount);
        pct = gross > 0 ? (discount / gross) * 100 : 0;
        setFieldValue(discountPercentInput, pctStr(pct));
      } else {
        pct = parseFloat(discountPercentInput && discountPercentInput.value) || 0;
        if (pct < 0) pct = 0;
        if (pct > 100) pct = 100;
        discount = round2(gross * pct / 100);
        setFieldValue(discountInput, amountStr(discount));
      }

      var total = round2(gross - discount);

      // Auto-fill the tendered amount with the total so the cashier never has to
      // key it in. It stays synced until they type their own figure; store
      // credit is settled later, so nothing is tendered up front.
      var isCredit = paymentMethodSelect && paymentMethodSelect.value === "credit";
      if (!tenderedDirty) {
        setFieldValue(tenderedInput, isCredit ? amountStr(0) : amountStr(total));
      }
      var tendered = parseFloat(tenderedInput && tenderedInput.value) || 0;
      var change = tendered - total;

      sumSubtotal.textContent = money(subtotal);
      sumTax.textContent = money(tax);
      sumDiscount.textContent = money(discount);
      sumTotal.textContent = money(total);
      sumChange.textContent = change > 0 ? money(change) : money(0);

      // Serialize the minimal payload the server needs.
      cartData.value = JSON.stringify(cart.map(function (i) {
        return { product_id: i.id, quantity: i.qty };
      }));

      checkoutBtn.disabled = cart.length === 0;
    }

    function renderResults(items) {
      resultsBox.innerHTML = "";
      if (!items.length) {
        var empty = document.createElement("div");
        empty.className = "pos-empty";
        empty.textContent = t("noMatches");
        resultsBox.appendChild(empty);
        return;
      }
      items.forEach(function (p) {
        var el = document.createElement("div");
        el.className = "pos-product";

        var info = document.createElement("div");
        var name = document.createElement("div");
        name.className = "p-name";
        name.textContent = p.name;
        var meta = document.createElement("div");
        meta.className = "p-meta";
        meta.textContent = p.sku + " · " + money(p.price) + " · " + p.stock + " " + t("inStock");
        info.appendChild(name);
        info.appendChild(meta);

        var add = document.createElement("button");
        add.type = "button";
        add.className = "btn btn-sm btn-primary";
        add.textContent = t("add");

        el.appendChild(info);
        el.appendChild(add);
        el.addEventListener("click", function () { addToCart(p); });
        resultsBox.appendChild(el);
      });
    }

    function doSearch(term) {
      fetch(searchUrl + "?q=" + encodeURIComponent(term), {
        headers: { "X-Requested-With": "XMLHttpRequest" },
      })
        .then(function (r) { return r.json(); })
        .then(function (data) { renderResults(data.results || []); })
        .catch(function () {
          var err = document.createElement("div");
          err.className = "pos-empty";
          err.textContent = t("searchFailed");
          resultsBox.innerHTML = "";
          resultsBox.appendChild(err);
        });
    }

    searchInput.addEventListener("input", function () {
      var term = searchInput.value.trim();
      clearTimeout(searchTimer);
      if (term.length < 1) { resultsBox.innerHTML = ""; return; }
      searchTimer = setTimeout(function () { doSearch(term); }, 200);
    });

    if (discountPercentInput) {
      discountPercentInput.addEventListener("input", function () {
        discountMode = "percent";
        recompute();
      });
    }
    if (discountInput) {
      discountInput.addEventListener("input", function () {
        discountMode = "amount";
        recompute();
      });
    }
    if (tenderedInput) {
      tenderedInput.addEventListener("input", function () {
        // An empty box resumes auto-fill; any typed figure the cashier owns.
        tenderedDirty = tenderedInput.value.trim() !== "";
        recompute();
      });
      // On blur, re-run so an emptied box refills with the amount due.
      tenderedInput.addEventListener("blur", recompute);
    }
    if (paymentMethodSelect) paymentMethodSelect.addEventListener("change", recompute);

    // Guard against submitting an empty cart.
    document.getElementById("checkout-form").addEventListener("submit", function (e) {
      if (cart.length === 0) {
        e.preventDefault();
        alert(t("addFirst"));
      }
    });

    renderCart();
    searchInput.focus();
  });
})();

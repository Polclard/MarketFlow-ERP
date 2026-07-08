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
    var discountInput = document.getElementById("id_discount_total");
    var tenderedInput = document.getElementById("id_amount_tendered");

    var sumSubtotal = document.getElementById("sum-subtotal");
    var sumTax = document.getElementById("sum-tax");
    var sumDiscount = document.getElementById("sum-discount");
    var sumTotal = document.getElementById("sum-total");
    var sumChange = document.getElementById("sum-change");

    var cart = []; // { id, name, price, tax, stock, qty }
    var searchTimer = null;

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
      var subtotal = 0, tax = 0;
      cart.forEach(function (item) {
        var line = item.price * item.qty;
        subtotal += line;
        tax += line * (item.tax / 100);
      });
      var discount = parseFloat(discountInput && discountInput.value) || 0;
      if (discount < 0) discount = 0;
      var gross = subtotal + tax;
      if (discount > gross) discount = gross;
      var total = gross - discount;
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

    if (discountInput) discountInput.addEventListener("input", recompute);
    if (tenderedInput) tenderedInput.addEventListener("input", recompute);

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

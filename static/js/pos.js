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
    // Minor-unit decimal places for the active currency: 2 for the dollar, 0
    // for the Macedonian denar (whole numbers). Drives both rounding and display.
    var currencyDecimals = parseInt(root.getAttribute("data-currency-decimals"), 10);
    if (isNaN(currencyDecimals)) currencyDecimals = 2;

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
    var customerSelect = document.getElementById("id_customer");
    var pointsInput = document.getElementById("id_points_redeemed");
    var pointsHint = document.getElementById("points-hint");

    var sumSubtotal = document.getElementById("sum-subtotal");
    var sumTax = document.getElementById("sum-tax");
    var rowRealPrice = document.getElementById("row-real-price");
    var sumRealPrice = document.getElementById("sum-real-price");
    var sumDiscountPct = document.getElementById("sum-discount-pct");
    var sumDiscount = document.getElementById("sum-discount");
    var sumTotal = document.getElementById("sum-total");
    var rowPoints = document.getElementById("row-points");
    var sumPoints = document.getElementById("sum-points");
    var rowAmountDue = document.getElementById("row-amount-due");
    var sumAmountDue = document.getElementById("sum-amount-due");
    var sumChange = document.getElementById("sum-change");

    // Points balance per customer id, so redemption can be capped at the card's
    // balance the instant a customer is selected. The server re-checks it.
    var customerPoints = {};
    var cpEl = document.getElementById("customer-points");
    if (cpEl) {
      try { customerPoints = JSON.parse(cpEl.textContent); } catch (e) { /* none */ }
    }

    // Points available on the currently selected customer's card (0 = walk-in).
    function availablePoints() {
      if (!customerSelect || !customerSelect.value) return 0;
      var p = customerPoints[customerSelect.value];
      return p ? parseInt(p, 10) || 0 : 0;
    }

    // Enable the points input only for a customer that actually has points, and
    // show how many are on the card (or why redemption is unavailable).
    function updatePointsAvailability() {
      if (!pointsInput) return;
      var avail = availablePoints();
      var hasCustomer = customerSelect && customerSelect.value;
      if (!hasCustomer) {
        pointsInput.value = "0";
        pointsInput.disabled = true;
        if (pointsHint) pointsHint.style.display = "none";
      } else if (avail <= 0) {
        pointsInput.value = "0";
        pointsInput.disabled = true;
        if (pointsHint) {
          pointsHint.textContent = t("pointsNone");
          pointsHint.style.display = "block";
        }
      } else {
        pointsInput.disabled = false;
        if (pointsHint) {
          pointsHint.textContent = t("pointsAvailable", { points: avail });
          pointsHint.style.display = "block";
        }
      }
    }

    var cart = []; // { id, name, price, tax, stock, qty }
    var searchTimer = null;

    // The discount is entered as a percentage. The cashier types "10" and the
    // POS subtracts 10% of the price; the resulting amount is written to the
    // hidden discount_total field the server bills from, and re-derived
    // whenever the cart changes so the total always reflects the current sale.
    // The tendered amount auto-fills with the total until the cashier types
    // their own figure (e.g. the cash a customer handed over).
    var tenderedDirty = false;

    // Round to the currency's precision the same way the server does (HALF_UP),
    // so the auto-filled tender matches the total the server computes at
    // checkout. With the denar (0 decimals) every amount lands on a whole ден.
    function roundMoney(n) {
      var factor = Math.pow(10, currencyDecimals);
      return Math.round((Number(n) + Number.EPSILON) * factor) / factor;
    }
    // A plain numeric string for the <input> value (never currency-formatted).
    function amountStr(n) { return roundMoney(n).toFixed(currencyDecimals); }
    // Percentage display, trimmed of trailing zeros ("10", "12.5").
    function pctStr(n) { return String(Math.round(Number(n) * 100) / 100); }
    function isActive(el) { return !!el && el === document.activeElement; }
    // Set a field's value without clobbering it while the cashier is typing
    // into that same field.
    function setFieldValue(el, val) {
      if (el && !isActive(el) && el.value !== val) el.value = val;
    }

    // Format money the same way the server-side `currency` filter does:
    // English → "$1,234.50"; Macedonian → "1.235 ден" (whole denars).
    function money(n) {
      var fixed = roundMoney(n).toFixed(currencyDecimals);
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
      // auto-filled tender — match what checkout computes to the minor unit
      // (a cent for the dollar, a whole denar for Macedonian).
      var subtotal = 0, tax = 0;
      cart.forEach(function (item) {
        var line = roundMoney(item.price * item.qty);
        subtotal += line;
        tax += roundMoney(line * item.tax / 100);
      });
      subtotal = roundMoney(subtotal);
      tax = roundMoney(tax);
      var gross = roundMoney(subtotal + tax);

      // Derive the discount amount from the percentage the cashier entered and
      // write it to the hidden discount_total field the server bills from.
      var pct = parseFloat(discountPercentInput && discountPercentInput.value) || 0;
      if (pct < 0) pct = 0;
      if (pct > 100) pct = 100;
      var discount = roundMoney(gross * pct / 100);
      setFieldValue(discountInput, amountStr(discount));

      var total = roundMoney(gross - discount);

      // Store-card points redemption. A point is worth one whole unit of
      // currency, so cap redemption at the card's balance and the whole part of
      // the total; the amount due is what's left to pay in money.
      var pointsCap = Math.min(availablePoints(), Math.floor(total));
      if (pointsCap < 0) pointsCap = 0;
      if (pointsInput) pointsInput.max = String(pointsCap);
      var pointsUsed = 0;
      if (pointsInput && !pointsInput.disabled) {
        pointsUsed = parseInt(pointsInput.value, 10);
        if (isNaN(pointsUsed) || pointsUsed < 0) pointsUsed = 0;
        if (pointsUsed > pointsCap) pointsUsed = pointsCap;
        setFieldValue(pointsInput, String(pointsUsed));
      }
      var amountDue = roundMoney(total - pointsUsed);
      if (amountDue < 0) amountDue = 0;

      // Auto-fill the tendered amount with the amount due (total minus any points
      // used) so the cashier never has to key it in. It stays synced until they
      // type their own figure; store credit is settled later, so nothing is
      // tendered up front.
      var isCredit = paymentMethodSelect && paymentMethodSelect.value === "credit";
      if (!tenderedDirty) {
        setFieldValue(tenderedInput, isCredit ? amountStr(0) : amountStr(amountDue));
      }
      var tendered = parseFloat(tenderedInput && tenderedInput.value) || 0;
      var change = tendered - amountDue;

      sumSubtotal.textContent = money(subtotal);
      sumTax.textContent = money(tax);
      // Show the cashier the price the discount is taken off, the percentage
      // applied, and the amount it subtracts. The "before discount" line only
      // appears when a discount is active (otherwise it just repeats the total).
      if (rowRealPrice) rowRealPrice.style.display = discount > 0 ? "flex" : "none";
      if (sumRealPrice) sumRealPrice.textContent = money(gross);
      if (sumDiscountPct) sumDiscountPct.textContent = pctStr(pct);
      sumDiscount.textContent = (discount > 0 ? "−" : "") + money(discount);
      sumTotal.textContent = money(total);
      // Points and the remaining amount due only appear once points are applied.
      if (rowPoints) rowPoints.style.display = pointsUsed > 0 ? "flex" : "none";
      if (sumPoints) sumPoints.textContent = (pointsUsed > 0 ? "−" : "") + money(pointsUsed);
      if (rowAmountDue) rowAmountDue.style.display = pointsUsed > 0 ? "flex" : "none";
      if (sumAmountDue) sumAmountDue.textContent = money(amountDue);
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
        info.style.display = "grid";
        info.style.gridTemplateColumns = "90px 1fr";
        info.style.columnGap = "5px";
        info.style.alignItems = "center";

        var imageBox = document.createElement("div");
        imageBox.style.display = "flex";
        imageBox.style.flexDirection = "column";
        imageBox.style.alignItems = "center";
        imageBox.style.justifyContent = "center";
        imageBox.style.borderRight = "1px solid #ccc";
        imageBox.style.paddingRight = "15px";
        imageBox.style.height = "70px";

        var image = document.createElement("img");
        image.src = p.image_url || "";
        image.width = 50;
        image.height = 50;
        image.style.objectFit = "cover";
        image.style.borderRadius = "4px";

        var barcode = document.createElement("div");
        barcode.className = "p-barcode";
        barcode.textContent = p.barcode || "";
        barcode.style.fontSize = "11px";
        barcode.style.marginTop = "4px";
        barcode.style.textAlign = "center";

        imageBox.appendChild(image);
        imageBox.appendChild(barcode);

        var text = document.createElement("div");
        text.style.display = "flex";
        text.style.flexDirection = "column";

        var name = document.createElement("div");
        name.className = "p-name";
        name.textContent = p.name;
        var meta = document.createElement("div");
        meta.className = "p-meta";
        meta.textContent = p.sku + " · " + money(p.price) + " · " + p.stock + " " + t("inStock");

        text.appendChild(name);
        text.appendChild(meta);

        info.appendChild(imageBox);
        info.appendChild(text);

        var add = document.createElement("button");
        add.type = "button";
        add.className = "btn btn-sm btn-primary";
        add.textContent = t("add");

        el.appendChild(info);
        el.appendChild(add);

        el.addEventListener("click", function () {
          addToCart(p);
        });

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
      discountPercentInput.addEventListener("input", recompute);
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
    if (customerSelect) {
      customerSelect.addEventListener("change", function () {
        updatePointsAvailability();
        recompute();
      });
    }
    if (pointsInput) {
      pointsInput.addEventListener("input", recompute);
      pointsInput.addEventListener("blur", recompute);
    }

    // Guard against submitting an empty cart.
    document.getElementById("checkout-form").addEventListener("submit", function (e) {
      if (cart.length === 0) {
        e.preventDefault();
        alert(t("addFirst"));
      }
    });

    updatePointsAvailability();
    renderCart();
    searchInput.focus();
  });
})();

import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from apps.accounts.permissions import Role
from apps.inventory.models import Category, Product
from apps.inventory.services import receive_stock

from .models import Customer, Invoice, Sale
from .services import SaleError, create_sale, record_payment, void_sale

User = get_user_model()


def make_cashier():
    return User.objects.create_user(
        username="cash", email="cash@example.com",
        password="StrongPass123!", role=Role.CASHIER,
    )


def make_customer(points=0):
    customer = Customer.objects.create(name="Loyal Larry", email="larry@example.com")
    if points:
        customer.loyalty_points = points
        customer.save(update_fields=["loyalty_points"])
    return customer


def make_product(sku, price, tax="0", stock="100"):
    cat = Category.objects.get_or_create(name="Test")[0]
    p = Product.objects.create(
        name=f"P-{sku}", sku=sku, category=cat,
        cost_price=Decimal("1.00"), sale_price=Decimal(price), tax_rate=Decimal(tax),
    )
    receive_stock(p, stock)
    p.refresh_from_db()
    return p


class CreateSaleTests(TestCase):
    def setUp(self):
        self.cashier = make_cashier()
        self.p1 = make_product("A", "2.00", tax="0", stock="10")
        self.p2 = make_product("B", "5.00", tax="10", stock="10")

    def test_totals_computed_server_side(self):
        sale = create_sale(
            cashier=self.cashier,
            lines=[{"product_id": self.p1.pk, "quantity": 2},
                   {"product_id": self.p2.pk, "quantity": 1}],
            payment_method="cash", amount_tendered=Decimal("100"),
        )
        # 2*2.00 = 4.00 subtotal (no tax) ; 1*5.00 = 5.00 subtotal, tax 0.50
        self.assertEqual(sale.subtotal, Decimal("9.00"))
        self.assertEqual(sale.tax_total, Decimal("0.50"))
        self.assertEqual(sale.total, Decimal("9.50"))
        self.assertEqual(sale.change_due, Decimal("90.50"))

    def test_prices_taken_from_db_not_client(self):
        # Even if a caller passed extra keys, only product_id & quantity are used.
        sale = create_sale(
            cashier=self.cashier,
            lines=[{"product_id": self.p1.pk, "quantity": 1, "price": "0.01"}],
            payment_method="cash", amount_tendered=Decimal("100"),
        )
        item = sale.items.get()
        self.assertEqual(item.unit_price, Decimal("2.00"))  # DB price, not 0.01

    def test_stock_decremented(self):
        create_sale(
            cashier=self.cashier,
            lines=[{"product_id": self.p1.pk, "quantity": 3}],
            payment_method="cash", amount_tendered=Decimal("100"),
        )
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.quantity_in_stock, Decimal("7.000"))

    def test_insufficient_stock_rolls_back_entire_sale(self):
        with self.assertRaises(SaleError):
            create_sale(
                cashier=self.cashier,
                lines=[{"product_id": self.p1.pk, "quantity": 2},
                       {"product_id": self.p2.pk, "quantity": 999}],
                payment_method="cash", amount_tendered=Decimal("100"),
            )
        # Nothing persisted, first product's stock unchanged.
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.quantity_in_stock, Decimal("10.000"))
        self.assertEqual(Sale.objects.count(), 0)

    def test_insufficient_tender_rejected(self):
        with self.assertRaises(SaleError):
            create_sale(
                cashier=self.cashier,
                lines=[{"product_id": self.p2.pk, "quantity": 1}],
                payment_method="cash", amount_tendered=Decimal("1.00"),
            )

    def test_empty_cart_rejected(self):
        with self.assertRaises(SaleError):
            create_sale(cashier=self.cashier, lines=[], payment_method="cash")

    def test_negative_quantity_rejected(self):
        with self.assertRaises(SaleError):
            create_sale(
                cashier=self.cashier,
                lines=[{"product_id": self.p1.pk, "quantity": -1}],
                payment_method="cash", amount_tendered=Decimal("100"),
            )

    def test_paid_invoice_created(self):
        sale = create_sale(
            cashier=self.cashier,
            lines=[{"product_id": self.p1.pk, "quantity": 1}],
            payment_method="cash", amount_tendered=Decimal("100"),
        )
        self.assertEqual(sale.invoice.status, Invoice.Status.PAID)

    def test_credit_sale_is_unpaid(self):
        sale = create_sale(
            cashier=self.cashier,
            lines=[{"product_id": self.p1.pk, "quantity": 1}],
            payment_method="credit", amount_tendered=Decimal("0"),
        )
        self.assertEqual(sale.invoice.status, Invoice.Status.UNPAID)
        self.assertEqual(sale.invoice.balance_due, sale.total)


class MacedonianRoundingTests(TestCase):
    """In Macedonian the denar has no sub-unit, so every stored money value on
    a sale must be a whole number — the calculation itself rounds to 1 ден."""

    def setUp(self):
        from django.utils import translation

        translation.activate("mk")
        self.addCleanup(translation.deactivate)
        self.cashier = make_cashier()
        # A price and tax that produce fractions the dollar would keep as cents.
        self.product = make_product("MK", "1.49", tax="18", stock="100")

    def _assert_whole(self, *values):
        for value in values:
            self.assertEqual(value, value.to_integral_value(), f"{value} is not whole")

    def test_line_and_sale_totals_are_whole_denars(self):
        sale = create_sale(
            cashier=self.cashier,
            lines=[{"product_id": self.product.pk, "quantity": 3}],
            payment_method="cash", amount_tendered=Decimal("100"),
        )
        # 1.49 * 3 = 4.47 -> 4 ден subtotal; tax 18% of 4 = 0.72 -> 1 ден.
        self.assertEqual(sale.subtotal, Decimal("4"))
        self.assertEqual(sale.tax_total, Decimal("1"))
        self.assertEqual(sale.total, Decimal("5"))
        self.assertEqual(sale.change_due, Decimal("95"))
        self._assert_whole(
            sale.subtotal, sale.tax_total, sale.total, sale.change_due
        )
        item = sale.items.get()
        self._assert_whole(item.line_subtotal, item.line_tax, item.line_total)

    def test_discount_is_rounded_to_whole_denar(self):
        sale = create_sale(
            cashier=self.cashier,
            lines=[{"product_id": self.product.pk, "quantity": 3}],
            payment_method="cash", amount_tendered=Decimal("100"),
            discount_total=Decimal("1.5"),  # cashier/JS figure, half a denar
        )
        self.assertEqual(sale.discount_total, Decimal("2"))  # HALF_UP to 2 ден
        self._assert_whole(sale.discount_total, sale.total)


class VoidSaleTests(TestCase):
    def setUp(self):
        self.cashier = make_cashier()
        self.p = make_product("A", "2.00", stock="10")
        self.sale = create_sale(
            cashier=self.cashier,
            lines=[{"product_id": self.p.pk, "quantity": 4}],
            payment_method="cash", amount_tendered=Decimal("100"),
        )

    def test_void_restores_stock(self):
        self.p.refresh_from_db()
        self.assertEqual(self.p.quantity_in_stock, Decimal("6.000"))
        void_sale(self.sale, user=self.cashier, reason="customer changed mind")
        self.p.refresh_from_db()
        self.assertEqual(self.p.quantity_in_stock, Decimal("10.000"))
        self.sale.refresh_from_db()
        self.assertEqual(self.sale.status, Sale.Status.VOIDED)

    def test_double_void_rejected(self):
        void_sale(self.sale, user=self.cashier, reason="mistake")
        with self.assertRaises(SaleError):
            void_sale(self.sale, user=self.cashier, reason="again")

    def test_void_requires_reason(self):
        with self.assertRaises(SaleError):
            void_sale(self.sale, user=self.cashier, reason="   ")


class PaymentTests(TestCase):
    def setUp(self):
        self.cashier = make_cashier()
        self.p = make_product("A", "10.00", stock="10")
        self.sale = create_sale(
            cashier=self.cashier,
            lines=[{"product_id": self.p.pk, "quantity": 1}],
            payment_method="credit", amount_tendered=Decimal("0"),
        )

    def test_record_partial_then_full_payment(self):
        inv = self.sale.invoice
        record_payment(inv, amount=Decimal("4.00"), method="cash", user=self.cashier)
        inv.refresh_from_db()
        self.assertEqual(inv.status, Invoice.Status.PARTIAL)
        record_payment(inv, amount=Decimal("6.00"), method="cash", user=self.cashier)
        inv.refresh_from_db()
        self.assertEqual(inv.status, Invoice.Status.PAID)
        self.assertEqual(inv.balance_due, Decimal("0.00"))

    def test_overpayment_rejected(self):
        with self.assertRaises(SaleError):
            record_payment(self.sale.invoice, amount=Decimal("999"),
                           method="cash", user=self.cashier)


class SaleItemLocalizationTests(TestCase):
    """Line-item names should follow the active language, not the snapshot."""

    def setUp(self):
        self.cashier = make_cashier()
        cat = Category.objects.get_or_create(name="Test")[0]
        self.product = Product.objects.create(
            name="Whole Milk 1L", name_mk="Полномасно млеко 1Л",
            sku="MILK", category=cat,
            cost_price=Decimal("0.90"), sale_price=Decimal("1.49"),
        )
        receive_stock(self.product, "50")
        self.product.refresh_from_db()
        self.sale = create_sale(
            cashier=self.cashier,
            lines=[{"product_id": self.product.pk, "quantity": 1}],
            payment_method="cash", amount_tendered=Decimal("100"),
        )
        self.item = self.sale.items.get()

    def test_snapshot_is_captured_in_english(self):
        # The stored snapshot stays the English name (audit / historical value).
        self.assertEqual(self.item.product_name, "Whole Milk 1L")

    def test_display_name_follows_language(self):
        from django.utils import translation
        with translation.override("mk"):
            self.assertEqual(self.item.display_name, "Полномасно млеко 1Л")
        with translation.override("en"):
            self.assertEqual(self.item.display_name, "Whole Milk 1L")

    def test_display_name_falls_back_to_snapshot(self):
        from django.utils import translation
        self.product.name_mk = ""
        self.product.save(update_fields=["name_mk"])
        with translation.override("mk"):
            self.assertEqual(self.item.display_name, "Whole Milk 1L")


class POSCurrencyTests(TestCase):
    """The POS must present the active language's currency, not a fixed '$'."""

    def setUp(self):
        self.cashier = make_cashier()
        self.client.force_login(self.cashier)

    def test_pos_uses_denar_config_in_macedonian(self):
        self.client.post("/i18n/setlang/", {"language": "mk", "next": "/sales/pos/"})
        html = self.client.get("/sales/pos/").content.decode("utf-8")
        self.assertIn('data-currency-symbol="ден"', html)
        self.assertIn('data-currency-after="1"', html)
        # The denar has no sub-unit, so the POS rounds/displays whole numbers.
        self.assertIn('data-currency-decimals="0"', html)
        self.assertNotIn('data-currency="$"', html)  # old hardcoded attribute is gone
        # Initial totals render through the language-aware currency filter.
        self.assertIn("0 ден", html)
        self.assertNotIn("0,00 ден", html)  # no fractional denar

    def test_pos_uses_dollar_config_in_english(self):
        self.client.post("/i18n/setlang/", {"language": "en", "next": "/sales/pos/"})
        html = self.client.get("/sales/pos/").content.decode("utf-8")
        self.assertIn('data-currency-symbol="$"', html)
        self.assertIn('data-currency-after="0"', html)
        self.assertIn('data-currency-decimals="2"', html)
        self.assertIn("$0.00", html)

    def test_pos_ships_translated_javascript_strings(self):
        import json

        self.client.post("/i18n/setlang/", {"language": "mk", "next": "/sales/pos/"})
        html = self.client.get("/sales/pos/").content.decode("utf-8")
        start = html.index('id="pos-i18n"')
        blob = html[html.index(">", start) + 1:html.index("</script>", start)]
        data = json.loads(blob)
        self.assertEqual(data["noMatches"], "Нема пронајдени производи.")
        self.assertIn("{qty}", data["onlyOf"])  # placeholder preserved for the browser


class POSCustomerPickerTests(TestCase):
    """The POS customer field is a classic dropdown: a single click to pick,
    a visible "Walk-in customer" default, and no typing required."""

    def setUp(self):
        from apps.sales.forms import CheckoutForm
        from apps.sales.models import Customer

        self.CheckoutForm = CheckoutForm
        self.cashier = make_cashier()
        self.client.force_login(self.cashier)
        Customer.objects.bulk_create([
            Customer(name=f"Client {i:03d}", email=f"c{i}@example.com")
            for i in range(20)
        ])
        self.customer = Customer.objects.get(email="c0@example.com")

    def test_customer_field_is_a_classic_dropdown(self):
        field_html = str(self.CheckoutForm()["customer"])
        # A real <select> listing the walk-in default plus every active
        # customer — not a search box the cashier must type into.
        self.assertIn("<select", field_html)
        self.assertNotIn("js-autocomplete", field_html)
        self.assertIn("Walk-in customer", field_html)
        self.assertEqual(field_html.count("<option"), 21)  # walk-in + 20 customers

    def test_checkout_form_validates_selected_customer(self):
        valid = self.CheckoutForm(
            data={"customer": str(self.customer.pk), "payment_method": "cash"}
        )
        self.assertTrue(valid.is_valid(), valid.errors)
        self.assertEqual(valid.cleaned_data["customer"], self.customer)

        walk_in = self.CheckoutForm(data={"payment_method": "cash"})
        self.assertTrue(walk_in.is_valid(), walk_in.errors)
        self.assertIsNone(walk_in.cleaned_data["customer"])

        bogus = self.CheckoutForm(data={"customer": "999999", "payment_method": "cash"})
        self.assertFalse(bogus.is_valid())


class POSAutoTenderAndDiscountTests(TestCase):
    """The POS auto-fills the tendered amount and takes the discount as a %.

    The heavy lifting is client-side (see static/js/pos.js): the cashier types
    a percentage, the amount it subtracts is derived and shown, and the derived
    amount rides along in a hidden field. These tests cover the server-side
    contract that makes it work: the form exposes a percentage field, keeps the
    amount as a hidden derived field, and — crucially — still builds the sale
    from the authoritative discount *amount*, never the percentage.
    """

    def setUp(self):
        from apps.sales.forms import CheckoutForm

        self.CheckoutForm = CheckoutForm
        self.cashier = make_cashier()
        self.client.force_login(self.cashier)

    def test_form_exposes_optional_percentage_field(self):
        form = self.CheckoutForm()
        self.assertIn("discount_percent", form.fields)
        # It must never be required — a cashier may leave it blank.
        self.assertFalse(form.fields["discount_percent"].required)

    def test_percentage_left_blank_is_valid(self):
        form = self.CheckoutForm(data={"payment_method": "cash"})
        self.assertTrue(form.is_valid(), form.errors)

    def test_pos_page_renders_percent_and_tender_inputs(self):
        html = self.client.get("/sales/pos/").content.decode("utf-8")
        self.assertIn('id="id_discount_percent"', html)
        self.assertIn('id="id_discount_total"', html)
        self.assertIn('id="id_amount_tendered"', html)

    def test_discount_amount_is_a_hidden_derived_field(self):
        # The cashier types a percentage only; the amount it subtracts is
        # derived by the POS JavaScript and carried in a hidden field.
        form = self.CheckoutForm()
        self.assertTrue(form.fields["discount_total"].widget.is_hidden)

    def test_pos_page_shows_discount_percentage_and_real_price(self):
        # The totals breakdown surfaces the percentage applied and the price the
        # discount is taken off, so the cashier sees all three figures.
        html = self.client.get("/sales/pos/").content.decode("utf-8")
        self.assertIn('id="sum-discount-pct"', html)
        self.assertIn('id="sum-real-price"', html)

    def test_checkout_uses_discount_amount_not_percentage(self):
        # A tampered/large percentage in the POST is ignored; the sale is built
        # solely from the discount amount the server receives.
        product = make_product("X", "10.00", tax="0", stock="10")
        resp = self.client.post("/sales/pos/checkout/", {
            "cart": json.dumps([{"product_id": product.pk, "quantity": 1}]),
            "payment_method": "cash",
            "discount_percent": "90",   # decorative only
            "discount_total": "2.00",   # authoritative
            "amount_tendered": "8.00",
        })
        self.assertEqual(resp.status_code, 302)
        sale = Sale.objects.latest("id")
        self.assertEqual(sale.discount_total, Decimal("2.00"))
        self.assertEqual(sale.total, Decimal("8.00"))
        self.assertEqual(sale.change_due, Decimal("0.00"))


@override_settings(LOYALTY_POINTS_EARN_PERCENT="1")
class LoyaltyPointsServiceTests(TestCase):
    """Store-card points: cards are issued automatically, points are earned on
    spend and can be redeemed as money (1 point = 1 денар) at checkout."""

    def setUp(self):
        self.cashier = make_cashier()
        self.customer = make_customer()
        # 100 per unit, no tax, so totals map cleanly to points at a 1% rate.
        self.product = make_product("LP", "100.00", tax="0", stock="100")

    def _sell(self, qty, **kwargs):
        return create_sale(
            cashier=self.cashier,
            lines=[{"product_id": self.product.pk, "quantity": qty}],
            payment_method=kwargs.pop("payment_method", "cash"),
            **kwargs,
        )

    def test_every_customer_gets_a_unique_card_number(self):
        other = Customer.objects.create(name="Second")
        self.assertTrue(self.customer.card_number)
        self.assertTrue(other.card_number)
        self.assertNotEqual(self.customer.card_number, other.card_number)

    def test_bulk_created_customers_get_distinct_cards(self):
        # bulk_create never calls save(); the field default must still number
        # each row uniquely.
        Customer.objects.bulk_create([Customer(name=f"C{i}") for i in range(5)])
        numbers = list(
            Customer.objects.exclude(pk=self.customer.pk).values_list(
                "card_number", flat=True
            )
        )
        self.assertTrue(all(numbers))
        self.assertEqual(len(numbers), len(set(numbers)))

    def test_points_are_earned_on_a_sale(self):
        sale = self._sell(10, customer=self.customer, amount_tendered=Decimal("1000"))
        # total 1000, earn 1% -> 10 points
        self.assertEqual(sale.points_earned, 10)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.loyalty_points, 10)

    def test_earned_points_are_floored(self):
        # total 150 -> 1% = 1.5 -> floored to 1 (never over-award).
        sale = create_sale(
            cashier=self.cashier, customer=self.customer,
            lines=[{"product_id": self.product.pk, "quantity": 1}],
            payment_method="cash", amount_tendered=Decimal("150"),
            discount_total=Decimal("0"),
        )
        # 100 total -> floor(1.0) = 1
        self.assertEqual(sale.points_earned, 1)

    def test_walk_in_customer_earns_nothing(self):
        sale = self._sell(10, customer=None, amount_tendered=Decimal("1000"))
        self.assertEqual(sale.points_earned, 0)

    def test_redeeming_points_reduces_the_amount_due(self):
        self.customer.loyalty_points = 200
        self.customer.save(update_fields=["loyalty_points"])
        sale = self._sell(
            10, customer=self.customer,
            amount_tendered=Decimal("800"), points_redeemed=200,
        )
        self.assertEqual(sale.total, Decimal("1000"))
        self.assertEqual(sale.points_redeemed, 200)
        self.assertEqual(sale.change_due, Decimal("0"))  # 800 due, 800 tendered
        # earn on the money value (800) -> 8 points; balance 200 - 200 + 8 = 8
        self.assertEqual(sale.points_earned, 8)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.loyalty_points, 8)
        self.assertEqual(sale.invoice.status, Invoice.Status.PAID)

    def test_paying_entirely_with_the_store_card(self):
        self.customer.loyalty_points = 1000
        self.customer.save(update_fields=["loyalty_points"])
        sale = self._sell(
            10, customer=self.customer,
            amount_tendered=Decimal("0"), points_redeemed=1000,
        )
        self.assertEqual(sale.change_due, Decimal("0"))
        self.assertEqual(sale.points_earned, 0)  # nothing paid in money
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.loyalty_points, 0)
        self.assertEqual(sale.invoice.status, Invoice.Status.PAID)
        # The full total is settled by a points payment in the ledger.
        points_payment = sale.invoice.payments.get(method="points")
        self.assertEqual(points_payment.amount, Decimal("1000"))

    def test_cannot_redeem_more_than_the_balance(self):
        self.customer.loyalty_points = 50
        self.customer.save(update_fields=["loyalty_points"])
        with self.assertRaises(SaleError):
            self._sell(
                10, customer=self.customer,
                amount_tendered=Decimal("1000"), points_redeemed=100,
            )
        self.assertEqual(Sale.objects.count(), 0)          # rolled back
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.loyalty_points, 50)  # untouched

    def test_cannot_redeem_more_than_the_total(self):
        self.customer.loyalty_points = 5000
        self.customer.save(update_fields=["loyalty_points"])
        with self.assertRaises(SaleError):
            self._sell(
                1, customer=self.customer,
                amount_tendered=Decimal("0"), points_redeemed=200,  # total is 100
            )

    def test_redeeming_requires_a_customer(self):
        with self.assertRaises(SaleError):
            self._sell(1, customer=None, amount_tendered=Decimal("100"),
                       points_redeemed=10)

    def test_voiding_restores_the_points_balance(self):
        self.customer.loyalty_points = 300
        self.customer.save(update_fields=["loyalty_points"])
        sale = self._sell(
            10, customer=self.customer,
            amount_tendered=Decimal("800"), points_redeemed=200,
        )
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.loyalty_points, 108)  # 300 - 200 + 8
        void_sale(sale, user=self.cashier, reason="returned goods")
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.loyalty_points, 300)  # exactly as before


@override_settings(LOYALTY_POINTS_EARN_PERCENT="1")
class LoyaltyPOSTests(TestCase):
    """The POS form and page must expose points redemption safely."""

    def setUp(self):
        from apps.sales.forms import CheckoutForm

        self.CheckoutForm = CheckoutForm
        self.cashier = make_cashier()
        self.client.force_login(self.cashier)

    def test_money_payment_dropdown_excludes_points(self):
        # Points are redeemed through their own input, not chosen as the money
        # payment method — so "points" must not appear in the dropdown.
        html = str(self.CheckoutForm()["payment_method"])
        self.assertNotIn('value="points"', html)

    def test_points_require_a_selected_customer(self):
        form = self.CheckoutForm(data={"payment_method": "cash", "points_redeemed": "10"})
        self.assertFalse(form.is_valid())
        self.assertIn("points_redeemed", form.errors)

    def test_pos_page_exposes_points_input_and_balances(self):
        customer = make_customer(points=40)
        html = self.client.get("/sales/pos/").content.decode("utf-8")
        self.assertIn('id="id_points_redeemed"', html)
        self.assertIn('id="customer-points"', html)
        start = html.index('id="customer-points"')
        blob = html[html.index(">", start) + 1:html.index("</script>", start)]
        self.assertEqual(json.loads(blob)[str(customer.pk)], 40)

    def test_checkout_redeems_points_end_to_end(self):
        customer = make_customer(points=50)
        product = make_product("PZ", "200.00", tax="0", stock="10")
        resp = self.client.post("/sales/pos/checkout/", {
            "cart": json.dumps([{"product_id": product.pk, "quantity": 1}]),
            "customer": str(customer.pk),
            "payment_method": "cash",
            "points_redeemed": "50",
            "amount_tendered": "150",  # 200 total - 50 points
        })
        self.assertEqual(resp.status_code, 302)
        sale = Sale.objects.latest("id")
        self.assertEqual(sale.points_redeemed, 50)
        self.assertEqual(sale.total, Decimal("200.00"))
        customer.refresh_from_db()
        # 50 - 50 redeemed + floor(1% of 150 = 1) earned = 1
        self.assertEqual(customer.loyalty_points, 1)


class ProductSearchTests(TestCase):
    """The POS live search must not crash on products that have no image.

    Accessing ``.url`` on an empty ImageField raises ValueError, so the view
    has to guard with ``if p.image`` to keep ``/sales/pos/search/`` from
    500-ing the moment an active product has no photo (issue #39).
    """

    def setUp(self):
        self.cashier = make_cashier()
        self.client.force_login(self.cashier)

    def test_search_returns_imageless_product_without_crashing(self):
        product = make_product("NOIMG", "50.00")  # created without an image
        self.assertFalse(product.image)

        resp = self.client.get("/sales/pos/search/", {"q": product.sku})

        self.assertEqual(resp.status_code, 200)
        results = resp.json()["results"]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], product.pk)
        self.assertEqual(results[0]["image_url"], "")

import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from apps.accounts.permissions import Role
from apps.inventory.models import Category, Product
from apps.inventory.services import receive_stock

from .models import (
    CashDrawerShift,
    CashMovement,
    Customer,
    Invoice,
    Sale,
    SaleReturn,
)
from .services import (
    SaleError,
    close_shift,
    compute_shift_summary,
    create_return,
    create_sale,
    open_shift,
    record_cash_movement,
    record_payment,
    void_sale,
)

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


class ReturnSaleTests(TestCase):
    """Partial returns / refunds against a completed sale (issue #42)."""

    def setUp(self):
        self.cashier = make_cashier()
        self.p = make_product("A", "10.00", stock="10")
        self.sale = create_sale(
            cashier=self.cashier,
            lines=[{"product_id": self.p.pk, "quantity": 5}],
            payment_method="cash", amount_tendered=Decimal("100"),
        )
        self.item = self.sale.items.get()

    def _return(self, qty, **kwargs):
        kwargs.setdefault("reason", "customer returned goods")
        kwargs.setdefault("refund_method", "cash")
        return create_return(
            self.sale, user=self.cashier,
            lines=[{"sale_item_id": self.item.pk, "quantity": qty}],
            **kwargs,
        )

    def test_partial_return_restocks_only_returned_units(self):
        self.p.refresh_from_db()
        self.assertEqual(self.p.quantity_in_stock, Decimal("5.000"))  # 10 − 5 sold
        self._return(2)
        self.p.refresh_from_db()
        self.assertEqual(self.p.quantity_in_stock, Decimal("7.000"))  # 5 + 2 back

    def test_original_sale_is_left_intact(self):
        self._return(2)
        self.sale.refresh_from_db()
        self.assertEqual(self.sale.status, Sale.Status.COMPLETED)
        self.assertEqual(self.sale.total, Decimal("50.00"))  # unchanged
        self.assertEqual(self.item.returned_quantity, Decimal("2.000"))
        self.assertEqual(self.item.returnable_quantity, Decimal("3.000"))

    def test_credit_note_records_the_refund(self):
        ret = self._return(2)
        self.assertTrue(ret.number.startswith("CN-"))
        self.assertEqual(ret.total, Decimal("20.00"))  # 2 × 10.00
        self.assertEqual(ret.refund_method, "cash")
        line = ret.items.get()
        self.assertEqual(line.quantity, Decimal("2.000"))
        self.assertEqual(line.line_total, Decimal("20.00"))
        self.assertEqual(self.sale.returns.count(), 1)

    def test_cannot_return_more_than_sold(self):
        with self.assertRaises(SaleError):
            self._return(6)  # only 5 were sold

    def test_returns_are_capped_across_multiple_credit_notes(self):
        self._return(3)
        self._return(2)  # 5 total — exactly what was sold
        with self.assertRaises(SaleError):
            self._return(1)  # nothing left to return
        self.p.refresh_from_db()
        self.assertEqual(self.p.quantity_in_stock, Decimal("10.000"))

    def test_a_voided_sale_cannot_be_returned(self):
        void_sale(self.sale, user=self.cashier, reason="mistake")
        with self.assertRaises(SaleError):
            self._return(1)

    def test_return_requires_a_reason(self):
        with self.assertRaises(SaleError):
            self._return(1, reason="   ")

    def test_return_requires_at_least_one_line(self):
        with self.assertRaises(SaleError):
            create_return(
                self.sale, user=self.cashier, lines=[],
                refund_method="cash", reason="nothing",
            )

    def test_return_is_atomic_when_a_line_is_invalid(self):
        p2 = make_product("B", "5.00", stock="10")
        sale = create_sale(
            cashier=self.cashier,
            lines=[{"product_id": self.p.pk, "quantity": 2},
                   {"product_id": p2.pk, "quantity": 2}],
            payment_method="cash", amount_tendered=Decimal("100"),
        )
        i1 = sale.items.get(product=self.p)
        i2 = sale.items.get(product=p2)
        self.p.refresh_from_db()
        stock_before = self.p.quantity_in_stock
        with self.assertRaises(SaleError):
            create_return(
                sale, user=self.cashier,
                lines=[{"sale_item_id": i1.pk, "quantity": 1},
                       {"sale_item_id": i2.pk, "quantity": 999}],  # over-returns
                refund_method="cash", reason="partial",
            )
        # Nothing persisted: no credit note, first product's stock unchanged.
        self.assertEqual(SaleReturn.objects.count(), 0)
        self.p.refresh_from_db()
        self.assertEqual(self.p.quantity_in_stock, stock_before)

    def test_discount_is_prorated_so_full_return_refunds_the_sale_total(self):
        p = make_product("DISC", "100.00", stock="10")
        sale = create_sale(
            cashier=self.cashier,
            lines=[{"product_id": p.pk, "quantity": 2}],
            payment_method="cash", amount_tendered=Decimal("1000"),
            discount_total=Decimal("20"),  # 10% off 200
        )
        item = sale.items.get()
        ret = create_return(
            sale, user=self.cashier,
            lines=[{"sale_item_id": item.pk, "quantity": 2}],
            refund_method="cash", reason="all back",
        )
        self.assertEqual(sale.total, Decimal("180.00"))
        self.assertEqual(ret.discount_total, Decimal("20.00"))
        self.assertEqual(ret.total, Decimal("180.00"))  # never more than paid

    def test_points_refund_credits_the_store_card(self):
        customer = make_customer(points=0)
        sale = create_sale(
            cashier=self.cashier,
            lines=[{"product_id": self.p.pk, "quantity": 2}],  # 20.00, earns 0
            payment_method="cash", amount_tendered=Decimal("100"),
            customer=customer,
        )
        item = sale.items.get()
        ret = create_return(
            sale, user=self.cashier,
            lines=[{"sale_item_id": item.pk, "quantity": 2}],
            refund_method="points", reason="store credit please",
        )
        customer.refresh_from_db()
        self.assertEqual(ret.points_refunded, 20)  # 1 point = 1 денар
        self.assertEqual(customer.loyalty_points, 20)

    def test_points_refund_requires_a_customer_card(self):
        with self.assertRaises(SaleError):
            self._return(1, refund_method="points")  # walk-in sale, no card

    def test_earned_points_are_clawed_back_on_return(self):
        customer = make_customer(points=0)
        big = make_product("BIG", "100.00", stock="10")
        sale = create_sale(
            cashier=self.cashier,
            lines=[{"product_id": big.pk, "quantity": 2}],  # 200 → earns 2 @ 1%
            payment_method="cash", amount_tendered=Decimal("1000"),
            customer=customer,
        )
        customer.refresh_from_db()
        self.assertEqual(customer.loyalty_points, 2)
        item = sale.items.get()
        ret = create_return(
            sale, user=self.cashier,
            lines=[{"sale_item_id": item.pk, "quantity": 1}],  # refund 100 → 1 point
            refund_method="cash", reason="one back",
        )
        customer.refresh_from_db()
        self.assertEqual(ret.points_reversed, 1)
        self.assertEqual(customer.loyalty_points, 1)  # 2 earned − 1 clawed back

    def test_cash_refund_reduces_expected_cash_on_the_shift(self):
        shift = open_shift(cashier=self.cashier, opening_float=Decimal("100"))
        p = make_product("TILL", "50.00", stock="10")
        sale = create_sale(
            cashier=self.cashier,
            lines=[{"product_id": p.pk, "quantity": 1}],
            payment_method="cash", amount_tendered=Decimal("50"),
            shift=shift,
        )
        item = sale.items.get()
        create_return(
            sale, user=self.cashier,
            lines=[{"sale_item_id": item.pk, "quantity": 1}],
            refund_method="cash", reason="refund", shift=shift,
        )
        summary = compute_shift_summary(shift)
        self.assertEqual(summary["refund_count"], 1)
        self.assertEqual(summary["cash_refunds"], Decimal("50.00"))
        # 100 float + 50 cash sale − 50 cash refund = 100 expected.
        self.assertEqual(summary["expected_cash"], Decimal("100.00"))


class ReturnSaleViewTests(TestCase):
    """The return flow end-to-end through the web views and permissions."""

    def setUp(self):
        self.manager = User.objects.create_user(
            username="mgr", email="mgr@example.com",
            password="StrongPass123!", role=Role.MANAGER,  # holds VOID_SALES
        )
        self.cashier = make_cashier()  # no VOID_SALES
        self.p = make_product("A", "10.00", stock="10")
        self.sale = create_sale(
            cashier=self.manager,
            lines=[{"product_id": self.p.pk, "quantity": 5}],
            payment_method="cash", amount_tendered=Decimal("100"),
        )
        self.item = self.sale.items.get()

    def test_sale_detail_shows_return_form_for_authorized_user(self):
        self.client.force_login(self.manager)
        html = self.client.get(f"/sales/{self.sale.pk}/").content.decode("utf-8")
        self.assertIn("Process a return", html)
        self.assertIn(f"qty_{self.item.pk}", html)

    def test_process_return_creates_credit_note_and_redirects(self):
        self.client.force_login(self.manager)
        resp = self.client.post(f"/sales/{self.sale.pk}/return/", {
            f"qty_{self.item.pk}": "2",
            "refund_method": "cash",
            "reason": "damaged item",
        })
        self.assertEqual(resp.status_code, 302)
        sale_return = SaleReturn.objects.get()
        self.assertEqual(resp.url, f"/sales/returns/{sale_return.pk}/")
        self.assertEqual(sale_return.total, Decimal("20.00"))
        self.p.refresh_from_db()
        self.assertEqual(self.p.quantity_in_stock, Decimal("7.000"))  # 5 + 2 back

    def test_return_view_rejects_over_return(self):
        self.client.force_login(self.manager)
        resp = self.client.post(f"/sales/{self.sale.pk}/return/", {
            f"qty_{self.item.pk}": "9",  # only 5 sold
            "refund_method": "cash",
            "reason": "too many",
        })
        self.assertEqual(resp.status_code, 302)  # bounced back to the sale
        self.assertEqual(SaleReturn.objects.count(), 0)

    def test_cashier_without_void_capability_cannot_return(self):
        self.client.force_login(self.cashier)
        resp = self.client.post(f"/sales/{self.sale.pk}/return/", {
            f"qty_{self.item.pk}": "1",
            "refund_method": "cash",
            "reason": "nope",
        })
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(SaleReturn.objects.count(), 0)

    def test_credit_note_page_renders(self):
        sale_return = create_return(
            self.sale, user=self.manager,
            lines=[{"sale_item_id": self.item.pk, "quantity": 2}],
            refund_method="cash", reason="damaged",
        )
        self.client.force_login(self.manager)
        html = self.client.get(f"/sales/returns/{sale_return.pk}/").content.decode("utf-8")
        self.assertIn(sale_return.number, html)
        self.assertIn(self.sale.number, html)

    def test_shift_detail_reports_cash_refund(self):
        shift = open_shift(cashier=self.manager, opening_float=Decimal("100"))
        sale = create_sale(
            cashier=self.manager,
            lines=[{"product_id": self.p.pk, "quantity": 1}],
            payment_method="cash", amount_tendered=Decimal("10"), shift=shift,
        )
        item = sale.items.get()
        create_return(
            sale, user=self.manager,
            lines=[{"sale_item_id": item.pk, "quantity": 1}],
            refund_method="cash", reason="refund", shift=shift,
        )
        self.client.force_login(self.manager)
        html = self.client.get(f"/sales/shifts/{shift.pk}/").content.decode("utf-8")
        self.assertIn("Cash refunds", html)  # Z-report reconciliation line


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


class CashDrawerServiceTests(TestCase):
    """Opening, cash-in/out, and closing a till session."""

    def setUp(self):
        self.cashier = make_cashier()

    def test_open_shift_creates_open_session_with_float(self):
        shift = open_shift(
            cashier=self.cashier, register_name="Front",
            opening_float=Decimal("100.00"),
        )
        self.assertTrue(shift.is_open)
        self.assertEqual(shift.opening_float, Decimal("100.00"))
        self.assertEqual(shift.register_name, "Front")
        self.assertEqual(shift.number, "Z-000001")  # numbered like a Z report
        self.assertEqual(CashDrawerShift.open_for(self.cashier), shift)

    def test_only_one_open_shift_per_cashier(self):
        open_shift(cashier=self.cashier, opening_float=Decimal("50"))
        with self.assertRaises(SaleError):
            open_shift(cashier=self.cashier, opening_float=Decimal("50"))
        self.assertEqual(CashDrawerShift.objects.count(), 1)

    def test_a_second_cashier_can_open_their_own_shift(self):
        other = User.objects.create_user(
            username="cash2", email="c2@example.com",
            password="StrongPass123!", role=Role.CASHIER,
        )
        s1 = open_shift(cashier=self.cashier, opening_float=Decimal("10"))
        s2 = open_shift(cashier=other, opening_float=Decimal("10"))
        self.assertNotEqual(s1.pk, s2.pk)
        self.assertTrue(s1.is_open and s2.is_open)

    def test_negative_float_rejected(self):
        with self.assertRaises(SaleError):
            open_shift(cashier=self.cashier, opening_float=Decimal("-1"))

    def test_cash_movements_in_and_out(self):
        shift = open_shift(cashier=self.cashier, opening_float=Decimal("100"))
        record_cash_movement(shift, movement_type="in", amount=Decimal("20"),
                             reason="float top-up", user=self.cashier)
        m = record_cash_movement(shift, movement_type="out", amount=Decimal("5"),
                                 reason="milk run", user=self.cashier)
        self.assertEqual(shift.movements.count(), 2)
        self.assertEqual(m.signed_amount, Decimal("-5"))

    def test_cash_movement_requires_reason_and_positive_amount(self):
        shift = open_shift(cashier=self.cashier, opening_float=Decimal("100"))
        with self.assertRaises(SaleError):
            record_cash_movement(shift, movement_type="in", amount=Decimal("10"),
                                 reason="  ", user=self.cashier)
        with self.assertRaises(SaleError):
            record_cash_movement(shift, movement_type="in", amount=Decimal("0"),
                                 reason="x", user=self.cashier)

    def test_cannot_move_cash_on_a_closed_shift(self):
        shift = open_shift(cashier=self.cashier, opening_float=Decimal("100"))
        close_shift(shift, counted_amount=Decimal("100"), user=self.cashier)
        with self.assertRaises(SaleError):
            record_cash_movement(shift, movement_type="in", amount=Decimal("10"),
                                 reason="late", user=self.cashier)

    def test_double_close_rejected(self):
        shift = open_shift(cashier=self.cashier, opening_float=Decimal("100"))
        close_shift(shift, counted_amount=Decimal("100"), user=self.cashier)
        with self.assertRaises(SaleError):
            close_shift(shift, counted_amount=Decimal("100"), user=self.cashier)


class CashDrawerReconciliationTests(TestCase):
    """The heart of the feature: expected cash and over/short."""

    def setUp(self):
        self.cashier = make_cashier()
        self.product = make_product("REC", "50.00", tax="0", stock="20")
        self.shift = open_shift(cashier=self.cashier, opening_float=Decimal("100.00"))

    def _sell(self, method="cash", tendered="50"):
        return create_sale(
            cashier=self.cashier,
            lines=[{"product_id": self.product.pk, "quantity": 1}],
            payment_method=method, amount_tendered=Decimal(tendered),
            shift=self.shift,
        )

    def test_expected_cash_counts_only_cash_net_of_change(self):
        # Cash sale: total 50, tendered 60 -> 10 change -> 50 into the drawer.
        self._sell(method="cash", tendered="60")
        # A card sale must NOT add to expected cash.
        self._sell(method="card", tendered="50")
        summary = compute_shift_summary(self.shift)
        self.assertEqual(summary["opening_float"], Decimal("100.00"))
        self.assertEqual(summary["cash_tendered"], Decimal("60.00"))
        self.assertEqual(summary["change_given"], Decimal("10.00"))
        self.assertEqual(summary["cash_sales"], Decimal("50.00"))
        self.assertEqual(summary["gross_sales"], Decimal("100.00"))  # both sales
        self.assertEqual(summary["expected_cash"], Decimal("150.00"))  # 100 + 50

    def test_paid_in_out_affect_expected_cash(self):
        self._sell(method="cash", tendered="50")  # +50
        record_cash_movement(self.shift, movement_type="in", amount=Decimal("20"),
                             reason="top-up", user=self.cashier)
        record_cash_movement(self.shift, movement_type="out", amount=Decimal("5"),
                             reason="petty", user=self.cashier)
        summary = compute_shift_summary(self.shift)
        # 100 float + 50 cash + 20 in - 5 out = 165
        self.assertEqual(summary["paid_in"], Decimal("20.00"))
        self.assertEqual(summary["paid_out"], Decimal("5.00"))
        self.assertEqual(summary["expected_cash"], Decimal("165.00"))

    def test_close_computes_and_snapshots_over_short(self):
        self._sell(method="cash", tendered="50")  # expected 150
        closed = close_shift(self.shift, counted_amount=Decimal("145"),
                             user=self.cashier)
        self.assertEqual(closed.status, CashDrawerShift.Status.CLOSED)
        self.assertEqual(closed.expected_cash, Decimal("150.00"))
        self.assertEqual(closed.counted_amount, Decimal("145.00"))
        self.assertEqual(closed.over_short, Decimal("-5.00"))  # short by 5
        self.assertIsNotNone(closed.closed_at)

    def test_voided_sale_excluded_from_expected_cash(self):
        sale = self._sell(method="cash", tendered="50")  # +50 -> expected 150
        void_sale(sale, user=self.cashier, reason="mistake")
        summary = compute_shift_summary(self.shift)
        self.assertEqual(summary["cash_sales"], Decimal("0.00"))
        self.assertEqual(summary["expected_cash"], Decimal("100.00"))  # float only
        self.assertEqual(summary["void_count"], 1)
        self.assertEqual(summary["void_total"], Decimal("50.00"))

    def test_tender_breakdown_groups_by_method(self):
        self._sell(method="cash", tendered="50")
        self._sell(method="card", tendered="50")
        summary = compute_shift_summary(self.shift)
        methods = {t["method"]: t for t in summary["tenders"]}
        self.assertEqual(methods["cash"]["amount"], Decimal("50.00"))
        self.assertEqual(methods["card"]["amount"], Decimal("50.00"))
        self.assertEqual(methods["cash"]["count"], 1)


class CashDrawerViewTests(TestCase):
    """The HTTP flow: opening, the Z report, cash movements and closing."""

    def setUp(self):
        self.cashier = make_cashier()
        self.client.force_login(self.cashier)
        self.product = make_product("V", "50.00", tax="0", stock="20")

    def test_open_shift_via_post_redirects_to_z_report(self):
        resp = self.client.post("/sales/shifts/open/", {
            "register_name": "Front", "opening_float": "100.00", "note": "",
        })
        shift = CashDrawerShift.objects.get()
        self.assertRedirects(resp, f"/sales/shifts/{shift.pk}/")
        self.assertTrue(shift.is_open)
        self.assertEqual(shift.cashier, self.cashier)

    def test_z_report_page_renders(self):
        shift = open_shift(cashier=self.cashier, opening_float=Decimal("100"))
        resp = self.client.get(f"/sales/shifts/{shift.pk}/")
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")
        self.assertIn("Cash reconciliation", html)
        self.assertIn("Expected in drawer", html)
        self.assertIn("Tender breakdown", html)

    def test_closed_z_report_renders(self):
        shift = open_shift(cashier=self.cashier, opening_float=Decimal("100"))
        close_shift(shift, counted_amount=Decimal("95"), user=self.cashier)  # short 5
        resp = self.client.get(f"/sales/shifts/{shift.pk}/")
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")
        self.assertIn("Over / short", html)
        self.assertIn("short by", html)  # the short-drawer alert

    def test_checkout_links_sale_to_open_shift(self):
        shift = open_shift(cashier=self.cashier, opening_float=Decimal("100"))
        resp = self.client.post("/sales/pos/checkout/", {
            "cart": json.dumps([{"product_id": self.product.pk, "quantity": 1}]),
            "payment_method": "cash",
            "amount_tendered": "50.00",
        })
        self.assertEqual(resp.status_code, 302)
        sale = Sale.objects.latest("id")
        self.assertEqual(sale.shift, shift)

    def test_checkout_without_open_shift_still_works(self):
        # Backwards compatible: no drawer open -> sale simply has no shift.
        resp = self.client.post("/sales/pos/checkout/", {
            "cart": json.dumps([{"product_id": self.product.pk, "quantity": 1}]),
            "payment_method": "cash",
            "amount_tendered": "50.00",
        })
        self.assertEqual(resp.status_code, 302)
        sale = Sale.objects.latest("id")
        self.assertIsNone(sale.shift_id)

    def test_pos_page_shows_open_shift_banner(self):
        open_shift(cashier=self.cashier, opening_float=Decimal("100"))
        html = self.client.get("/sales/pos/").content.decode("utf-8")
        self.assertIn("Till session Z-000001 open", html)

    def test_pos_page_prompts_to_open_a_shift(self):
        html = self.client.get("/sales/pos/").content.decode("utf-8")
        self.assertIn("No till session open", html)

    def test_close_via_post_reconciles(self):
        shift = open_shift(cashier=self.cashier, opening_float=Decimal("100"))
        self.client.post("/sales/pos/checkout/", {
            "cart": json.dumps([{"product_id": self.product.pk, "quantity": 1}]),
            "payment_method": "cash", "amount_tendered": "50.00",
        })
        resp = self.client.post(f"/sales/shifts/{shift.pk}/close/", {
            "counted_amount": "150.00", "note": "",
        })
        self.assertRedirects(resp, f"/sales/shifts/{shift.pk}/")
        shift.refresh_from_db()
        self.assertEqual(shift.status, CashDrawerShift.Status.CLOSED)
        self.assertEqual(shift.expected_cash, Decimal("150.00"))
        self.assertEqual(shift.over_short, Decimal("0.00"))

    def test_cash_movement_via_post(self):
        shift = open_shift(cashier=self.cashier, opening_float=Decimal("100"))
        resp = self.client.post(f"/sales/shifts/{shift.pk}/cash/", {
            "movement_type": "in", "amount": "25.00", "reason": "float top-up",
        })
        self.assertRedirects(resp, f"/sales/shifts/{shift.pk}/")
        self.assertEqual(shift.movements.count(), 1)

    def test_cashier_cannot_view_another_cashiers_shift(self):
        other = User.objects.create_user(
            username="cash2", email="c2@example.com",
            password="StrongPass123!", role=Role.CASHIER,
        )
        other_shift = open_shift(cashier=other, opening_float=Decimal("10"))
        resp = self.client.get(f"/sales/shifts/{other_shift.pk}/")
        self.assertEqual(resp.status_code, 404)


class CashDrawerPermissionTests(TestCase):
    """Capability boundaries around the cash drawer."""

    def _user(self, role, username):
        return User.objects.create_user(
            username=username, email=f"{username}@example.com",
            password="StrongPass123!", role=role,
        )

    def test_stock_clerk_cannot_access_cash_drawer(self):
        clerk = self._user(Role.STOCK_CLERK, "clerk")
        self.client.force_login(clerk)
        self.assertEqual(self.client.get("/sales/shifts/").status_code, 403)

    def test_accountant_can_view_but_not_operate(self):
        accountant = self._user(Role.ACCOUNTANT, "acct")
        cashier = self._user(Role.CASHIER, "cash")
        shift = open_shift(cashier=cashier, opening_float=Decimal("100"))
        self.client.force_login(accountant)
        # Oversight: can see the list and any Z report.
        self.assertEqual(self.client.get("/sales/shifts/").status_code, 200)
        self.assertEqual(self.client.get(f"/sales/shifts/{shift.pk}/").status_code, 200)
        # But cannot open or close (no MANAGE_CASH_DRAWER).
        self.assertEqual(self.client.get("/sales/shifts/open/").status_code, 403)
        resp = self.client.post(f"/sales/shifts/{shift.pk}/close/",
                                {"counted_amount": "100.00"})
        self.assertEqual(resp.status_code, 403)
        shift.refresh_from_db()
        self.assertTrue(shift.is_open)  # unchanged

    def test_manager_can_close_a_cashiers_shift(self):
        manager = self._user(Role.MANAGER, "mgr")
        cashier = self._user(Role.CASHIER, "cash")
        shift = open_shift(cashier=cashier, opening_float=Decimal("100"))
        self.client.force_login(manager)
        resp = self.client.post(f"/sales/shifts/{shift.pk}/close/",
                                {"counted_amount": "100.00"})
        self.assertRedirects(resp, f"/sales/shifts/{shift.pk}/")
        shift.refresh_from_db()
        self.assertEqual(shift.status, CashDrawerShift.Status.CLOSED)
        self.assertEqual(shift.closed_by, manager)

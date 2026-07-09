from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.permissions import Role
from apps.inventory.models import Category, Product
from apps.inventory.services import receive_stock

from .models import Invoice, Sale
from .services import SaleError, create_sale, record_payment, void_sale

User = get_user_model()


def make_cashier():
    return User.objects.create_user(
        username="cash", email="cash@example.com",
        password="StrongPass123!", role=Role.CASHIER,
    )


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
        self.assertNotIn('data-currency="$"', html)  # old hardcoded attribute is gone
        # Initial totals render through the language-aware currency filter.
        self.assertIn("0,00 ден", html)

    def test_pos_uses_dollar_config_in_english(self):
        self.client.post("/i18n/setlang/", {"language": "en", "next": "/sales/pos/"})
        html = self.client.get("/sales/pos/").content.decode("utf-8")
        self.assertIn('data-currency-symbol="$"', html)
        self.assertIn('data-currency-after="0"', html)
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


class POSCustomerPickerScaleTests(TestCase):
    """The POS customer picker must not render an <option> per customer, yet
    still validate a posted customer id against the active queryset."""

    def setUp(self):
        from apps.sales.forms import CheckoutForm
        from apps.sales.models import Customer

        self.CheckoutForm = CheckoutForm
        self.cashier = make_cashier()
        self.client.force_login(self.cashier)
        Customer.objects.bulk_create([
            Customer(name=("Acme" if i % 5 == 0 else "Client") + f" {i:04d}",
                     email=f"c{i}@example.com", phone=f"070{i:06d}")
            for i in range(300)
        ])
        self.customer = Customer.objects.get(email="c0@example.com")

    def test_pos_page_does_not_render_every_customer(self):
        html = self.client.get("/sales/pos/").content.decode("utf-8")
        # Only the blank "Walk-in customer" option should be rendered inline.
        self.assertIn("js-autocomplete", html)
        self.assertIn("customer-search", html)
        self.assertLessEqual(html.count('name="customer"'), 1)

    def test_checkout_form_bounded_but_validates_pk(self):
        form = self.CheckoutForm()
        self.assertLessEqual(str(form["customer"]).count("<option"), 1)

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

    def test_customer_search_endpoint_capped_and_gated(self):
        resp = self.client.get(reverse("sales:customer_search"), {"q": "Acme"})
        self.assertEqual(resp.status_code, 200)
        results = resp.json()["results"]
        self.assertLessEqual(len(results), 20)

        clerk = User.objects.create_user(
            "clerk", "clerk@example.com", "StrongPass123!", role=Role.STOCK_CLERK
        )
        self.client.force_login(clerk)  # stock clerk lacks process_sales
        resp = self.client.get(reverse("sales:customer_search"), {"q": "Acme"})
        self.assertEqual(resp.status_code, 403)

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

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

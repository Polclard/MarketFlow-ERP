from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.inventory.models import Category, Product

from .models import PurchaseOrder, PurchaseOrderItem, Supplier
from .services import cancel_purchase_order, receive_purchase_order


class PurchaseOrderTests(TestCase):
    def setUp(self):
        self.supplier = Supplier.objects.create(name="Acme")
        cat = Category.objects.get_or_create(name="Test")[0]
        self.product = Product.objects.create(
            name="Widget", sku="W-1", category=cat,
            cost_price=Decimal("1.00"), sale_price=Decimal("2.00"),
        )
        self.po = PurchaseOrder.objects.create(supplier=self.supplier)
        PurchaseOrderItem.objects.create(
            purchase_order=self.po, product=self.product,
            quantity=Decimal("50"), unit_cost=Decimal("1.20"),
        )
        self.po.recalculate_totals()

    def test_number_generated(self):
        self.assertTrue(self.po.number.startswith("PO-"))

    def test_totals_calculated(self):
        self.assertEqual(self.po.total, Decimal("60.00"))  # 50 * 1.20

    def test_receive_updates_stock_and_cost(self):
        receive_purchase_order(self.po, user=None)
        self.product.refresh_from_db()
        self.po.refresh_from_db()
        self.assertEqual(self.product.quantity_in_stock, Decimal("50.000"))
        self.assertEqual(self.product.cost_price, Decimal("1.20"))  # updated to PO cost
        self.assertEqual(self.po.status, PurchaseOrder.Status.RECEIVED)

    def test_double_receive_rejected(self):
        receive_purchase_order(self.po, user=None)
        with self.assertRaises(ValidationError):
            receive_purchase_order(self.po, user=None)

    def test_cancelled_po_cannot_be_received(self):
        cancel_purchase_order(self.po, user=None)
        with self.assertRaises(ValidationError):
            receive_purchase_order(self.po, user=None)

    def test_empty_po_cannot_be_received(self):
        empty = PurchaseOrder.objects.create(supplier=self.supplier)
        with self.assertRaises(ValidationError):
            receive_purchase_order(empty, user=None)

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import translation

from apps.accounts.permissions import Role
from apps.inventory.models import Category, Product

from .forms import PurchaseOrderItemForm, PurchaseOrderItemFormSet
from .models import PurchaseOrder, PurchaseOrderItem, Supplier
from .services import cancel_purchase_order, receive_purchase_order

User = get_user_model()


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


class PurchaseOrderItemFormTests(TestCase):
    def setUp(self):
        cat = Category.objects.get_or_create(name="Dairy")[0]
        self.product = Product.objects.create(
            name="Whole Milk 1L", name_mk="Полномасно млеко 1Л", sku="MILK-1",
            category=cat, cost_price=Decimal("1.00"), sale_price=Decimal("2.00"),
        )

    def _product_label(self):
        form = PurchaseOrderItemForm()
        return form.fields["product"].label_from_instance(self.product)

    def test_product_label_localized_in_macedonian(self):
        with translation.override("mk"):
            self.assertEqual(self._product_label(), "Полномасно млеко 1Л (MILK-1)")

    def test_product_label_english_by_default(self):
        with translation.override("en"):
            self.assertEqual(self._product_label(), "Whole Milk 1L (MILK-1)")

    def test_product_label_falls_back_when_translation_blank(self):
        self.product.name_mk = ""
        self.product.save(update_fields=["name_mk"])
        with translation.override("mk"):
            self.assertEqual(self._product_label(), "Whole Milk 1L (MILK-1)")


@override_settings(AXES_ENABLED=False)
class PurchaseOrderPickerScaleTests(TestCase):
    """The line-item product picker must not render an <option> per product,
    yet must still validate and save a posted product id like the old select."""

    @classmethod
    def setUpTestData(cls):
        cls.manager = User.objects.create_user(
            "mgr", "mgr@example.com", "StrongPass123!", role=Role.MANAGER
        )
        cls.supplier = Supplier.objects.create(name="Acme")
        cls.cat = Category.objects.create(name="Bulk", slug="bulk")
        Product.objects.bulk_create([
            Product(name=("Milk" if i % 5 == 0 else "Item") + f" {i:04d}",
                    sku=f"SKU-{i:04d}", category=cls.cat,
                    cost_price=Decimal("1.00"), sale_price=Decimal("2.00"))
            for i in range(500)
        ])
        cls.product = Product.objects.get(sku="SKU-0000")

    def setUp(self):
        self.client.force_login(self.manager)

    def test_form_renders_only_bounded_options(self):
        form = PurchaseOrderItemForm()
        html = str(form["product"])
        # An unbound row shows only the blank option — never 500.
        self.assertLessEqual(html.count("<option"), 1)
        self.assertIn("js-autocomplete", html)
        self.assertIn("data-autocomplete-url", html)

    def test_form_still_validates_posted_product(self):
        form = PurchaseOrderItemForm(
            data={"product": self.product.pk, "quantity": "3", "unit_cost": "1.00"}
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["product"], self.product)

    def test_create_view_saves_posted_product(self):
        prefix = PurchaseOrderItemFormSet().prefix
        data = {
            "supplier": self.supplier.pk,
            "order_date": "2026-07-09",
            f"{prefix}-TOTAL_FORMS": "3",
            f"{prefix}-INITIAL_FORMS": "0",
            f"{prefix}-MIN_NUM_FORMS": "1",
            f"{prefix}-MAX_NUM_FORMS": "1000",
            f"{prefix}-0-product": str(self.product.pk),
            f"{prefix}-0-quantity": "5",
            f"{prefix}-0-unit_cost": "1.25",
        }
        for row in (1, 2):
            data[f"{prefix}-{row}-product"] = ""
            data[f"{prefix}-{row}-quantity"] = ""
            data[f"{prefix}-{row}-unit_cost"] = ""
        resp = self.client.post(reverse("purchasing:po_create"), data)
        self.assertEqual(resp.status_code, 302)
        po = PurchaseOrder.objects.latest("id")
        self.assertEqual(po.items.count(), 1)
        self.assertEqual(po.items.get().product, self.product)

    def test_create_view_saves_more_than_four_items(self):
        """The old form rendered only four line rows; a user can now submit as
        many products as they add with the "Add another product" button."""
        prefix = PurchaseOrderItemFormSet().prefix
        products = list(Product.objects.order_by("sku")[:6])
        total = len(products)
        data = {
            "supplier": self.supplier.pk,
            "order_date": "2026-07-09",
            f"{prefix}-TOTAL_FORMS": str(total),
            f"{prefix}-INITIAL_FORMS": "0",
            f"{prefix}-MIN_NUM_FORMS": "1",
            f"{prefix}-MAX_NUM_FORMS": "1000",
        }
        for i, product in enumerate(products):
            data[f"{prefix}-{i}-product"] = str(product.pk)
            data[f"{prefix}-{i}-quantity"] = "2"
            data[f"{prefix}-{i}-unit_cost"] = "1.50"
        resp = self.client.post(reverse("purchasing:po_create"), data)
        self.assertEqual(resp.status_code, 302)
        po = PurchaseOrder.objects.latest("id")
        self.assertEqual(po.items.count(), total)
        self.assertGreater(total, 4)

    def test_create_form_exposes_add_row_controls(self):
        """The template must ship the add button and the empty-row template the
        JavaScript clones, so more rows can be added client-side."""
        resp = self.client.get(reverse("purchasing:po_create"))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('id="po-add-row"', html)
        self.assertIn('id="po-empty-form"', html)
        self.assertIn("__prefix__", html)

    def test_product_search_endpoint_capped_and_gated(self):
        resp = self.client.get(reverse("purchasing:product_search"), {"q": "Milk"})
        self.assertEqual(resp.status_code, 200)
        results = resp.json()["results"]
        self.assertLessEqual(len(results), 20)
        self.assertTrue(all("Milk" in r["text"] for r in results))

        cashier = User.objects.create_user(
            "cash", "cash@example.com", "StrongPass123!", role=Role.CASHIER
        )
        self.client.force_login(cashier)
        resp = self.client.get(reverse("purchasing:product_search"), {"q": "Milk"})
        self.assertEqual(resp.status_code, 403)

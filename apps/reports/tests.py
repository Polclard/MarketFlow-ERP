from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.permissions import Role
from apps.inventory.models import Category, Product

User = get_user_model()


@override_settings(AXES_ENABLED=False)
class InventoryReportScaleTests(TestCase):
    """The low-stock section must render a bounded preview, not every product,
    so the report stays usable with a large catalogue."""

    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(
            "owner", "owner@example.com", "StrongPass123!", role=Role.OWNER
        )
        cls.cat = Category.objects.create(name="Bulk", slug="bulk")
        # 250 products all at/below reorder level → all low stock.
        Product.objects.bulk_create([
            Product(name=f"P {i:04d}", sku=f"SKU-{i:04d}", category=cls.cat,
                    cost_price=Decimal("1.00"), sale_price=Decimal("2.00"),
                    quantity_in_stock=Decimal("0"), reorder_level=Decimal("5"))
            for i in range(250)
        ])

    def setUp(self):
        self.client.force_login(self.owner)

    def test_low_stock_list_is_capped_but_count_exact(self):
        resp = self.client.get(reverse("reports:inventory"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.context["low_stock"]), 100)
        self.assertEqual(resp.context["low_stock_count"], 250)

    def test_report_links_to_paginated_product_list(self):
        resp = self.client.get(reverse("reports:inventory"))
        html = resp.content.decode()
        self.assertIn("?low=1", html)

    def test_report_query_count_bounded(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as ctx:
            self.client.get(reverse("reports:inventory"))
        self.assertLess(len(ctx.captured_queries), 20)

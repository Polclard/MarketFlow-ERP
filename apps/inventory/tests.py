from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.permissions import Role

from .models import Category, Product, StockMovement
from .services import InsufficientStockError, adjust_stock, issue_stock, receive_stock

User = get_user_model()


def make_product(stock="0", **kwargs):
    cat = Category.objects.get_or_create(name="Test")[0]
    defaults = dict(
        name="Test Product", sku=kwargs.pop("sku", "T-001"), category=cat,
        cost_price=Decimal("1.00"), sale_price=Decimal("2.00"),
        reorder_level=Decimal("5"),
    )
    defaults.update(kwargs)
    product = Product.objects.create(**defaults)
    if Decimal(stock) > 0:
        receive_stock(product, stock)
    product.refresh_from_db()
    return product


class StockServiceTests(TestCase):
    def test_receive_increases_stock_and_logs_movement(self):
        p = make_product()
        receive_stock(p, 10, reference="PO-1")
        p.refresh_from_db()
        self.assertEqual(p.quantity_in_stock, Decimal("10.000"))
        m = StockMovement.objects.latest("id")
        self.assertEqual(m.movement_type, StockMovement.Type.IN)
        self.assertEqual(m.stock_after, Decimal("10.000"))

    def test_issue_decreases_stock(self):
        p = make_product(stock="10")
        issue_stock(p, 3)
        p.refresh_from_db()
        self.assertEqual(p.quantity_in_stock, Decimal("7.000"))

    def test_cannot_oversell(self):
        p = make_product(stock="2")
        with self.assertRaises(InsufficientStockError):
            issue_stock(p, 5)
        p.refresh_from_db()
        # Stock unchanged after the failed issue.
        self.assertEqual(p.quantity_in_stock, Decimal("2.000"))

    def test_adjust_sets_exact_quantity(self):
        p = make_product(stock="10")
        adjust_stock(p, Decimal("7"), reason="stock take")
        p.refresh_from_db()
        self.assertEqual(p.quantity_in_stock, Decimal("7.000"))
        m = StockMovement.objects.latest("id")
        self.assertEqual(m.movement_type, StockMovement.Type.ADJUSTMENT)

    def test_zero_movement_rejected(self):
        p = make_product(stock="5")
        with self.assertRaises(ValidationError):
            from .services import apply_stock_movement
            apply_stock_movement(p, delta=Decimal("0"),
                                 movement_type=StockMovement.Type.IN)


class ProductModelTests(TestCase):
    def test_low_stock_detection(self):
        p = make_product(stock="3", reorder_level=Decimal("5"))
        self.assertTrue(p.is_low_stock)
        low = Product.objects.low_stock()
        self.assertIn(p, low)

    def test_margin_and_stock_value(self):
        p = make_product(stock="4", cost_price=Decimal("1.50"),
                         sale_price=Decimal("2.50"))
        self.assertEqual(p.margin, Decimal("1.00"))
        self.assertEqual(p.stock_value, Decimal("6.00"))


@override_settings(AXES_ENABLED=False)
class ProductListPaginationTests(TestCase):
    """Large catalogues must paginate and filter on the backend so the page
    never loads every product at once."""

    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(
            "owner", "owner@example.com", "StrongPass123!", role=Role.OWNER
        )
        cls.cat = Category.objects.create(name="Food", slug="food")
        cls.other = Category.objects.create(name="Drink", slug="drink")
        products = []
        for i in range(120):
            products.append(Product(
                name=("Milk" if i % 4 == 0 else "Bread") + f" {i:03d}",
                sku=f"SKU-{i:03d}",
                category=cls.cat if i % 2 == 0 else cls.other,
                sale_price=Decimal("1.00"), cost_price=Decimal("0.50"),
                quantity_in_stock=Decimal("10"),
            ))
        Product.objects.bulk_create(products)

    def setUp(self):
        self.client.force_login(self.owner)

    def test_list_is_paginated_not_all_at_once(self):
        resp = self.client.get(reverse("inventory:product_list"))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context["is_paginated"])
        self.assertEqual(len(resp.context["page_obj"].object_list), 25)
        self.assertEqual(resp.context["paginator"].count, 120)

    def test_search_filters_on_backend(self):
        resp = self.client.get(reverse("inventory:product_list"), {"q": "Milk"})
        # 30 of 120 products are named "Milk".
        self.assertEqual(resp.context["paginator"].count, 30)

    def test_category_filter_on_backend(self):
        resp = self.client.get(
            reverse("inventory:product_list"), {"category": self.cat.pk}
        )
        self.assertEqual(resp.context["paginator"].count, 60)

    def test_pagination_links_preserve_filters(self):
        resp = self.client.get(
            reverse("inventory:product_list"), {"q": "Milk", "page": 1}
        )
        html = resp.content.decode()
        # The "next" link must keep the active search term, not reset it.
        self.assertIn("q=Milk", html)
        self.assertIn("page=2", html)


@override_settings(AXES_ENABLED=False)
class CategoryListTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(
            "owner", "owner@example.com", "StrongPass123!", role=Role.OWNER
        )
        cls.cats = [
            Category.objects.create(name=f"Category {i:03d}", slug=f"cat-{i:03d}",
                                    is_active=(i % 2 == 0))
            for i in range(60)
        ]
        # Give one category some products so the annotated count is exercised.
        for i in range(3):
            Product.objects.create(
                name=f"P{i}", sku=f"P-{i}", category=cls.cats[0],
                sale_price=Decimal("1"), cost_price=Decimal("1"),
            )

    def setUp(self):
        self.client.force_login(self.owner)

    def test_category_list_paginated(self):
        resp = self.client.get(reverse("inventory:category_list"))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context["is_paginated"])
        self.assertEqual(len(resp.context["page_obj"].object_list), 25)

    def test_category_product_count_annotated(self):
        resp = self.client.get(reverse("inventory:category_list"))
        first = {c.pk: c for c in resp.context["page_obj"].object_list}
        self.assertEqual(first[self.cats[0].pk].product_count, 3)

    def test_category_search_and_active_filter(self):
        resp = self.client.get(reverse("inventory:category_list"), {"q": "Category 001"})
        self.assertEqual(resp.context["paginator"].count, 1)
        resp = self.client.get(reverse("inventory:category_list"), {"active": "0"})
        self.assertTrue(all(not c.is_active for c in resp.context["page_obj"].object_list))
        self.assertEqual(resp.context["paginator"].count, 30)

    def test_category_list_query_count_bounded(self):
        # The per-row product COUNT was an N+1; with the annotation the query
        # count must not grow with the 25 categories rendered on the page.
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as ctx:
            self.client.get(reverse("inventory:category_list"))
        self.assertLess(len(ctx.captured_queries), 15)


class CaseInsensitiveSearchTests(TestCase):
    """Search must fold case for non-ASCII scripts (e.g. Macedonian Cyrillic).

    SQLite's native LIKE only lowercases ASCII, so ``icontains`` used to miss
    Cyrillic matches unless the exact case was typed. The Unicode ``like()``
    override in ``config.db_search`` fixes this for every case-insensitive
    lookup in the app.
    """

    def _search(self, term):
        return set(
            Product.objects.filter(name_mk__icontains=term).values_list(
                "name_mk", flat=True
            )
        )

    def test_lowercase_cyrillic_matches_capitalised_name(self):
        make_product(name="Apples", name_mk="Јаболка")
        # The exact bug from the issue: typing the lowercase "јаб" must find
        # the product stored as "Јаболка".
        self.assertEqual(self._search("јаб"), {"Јаболка"})

    def test_uppercase_cyrillic_still_matches(self):
        make_product(name="Apples", name_mk="Јаболка")
        self.assertEqual(self._search("Јаб"), {"Јаболка"})

    def test_mixed_case_cyrillic_in_the_middle(self):
        make_product(name="Milk", name_mk="Млеко Козјо")
        self.assertEqual(self._search("козјо"), {"Млеко Козјо"})

    def test_ascii_case_insensitivity_preserved(self):
        make_product(name="Apples", name_mk="APPLE Juice")
        self.assertEqual(self._search("apple"), {"APPLE Juice"})

    def test_special_like_characters_are_literal(self):
        make_product(name="Discount", name_mk="Попуст 50% off", sku="T-001")
        # "%" from the search term must be matched literally, not as a wildcard.
        self.assertEqual(self._search("50%"), {"Попуст 50% off"})
        make_product(name="Under", name_mk="под_црта", sku="T-002")
        self.assertEqual(self._search("д_ц"), {"под_црта"})

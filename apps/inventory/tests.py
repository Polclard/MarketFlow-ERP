from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from .models import Category, Product, StockMovement
from .services import InsufficientStockError, adjust_stock, issue_stock, receive_stock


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

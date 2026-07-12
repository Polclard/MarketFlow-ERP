from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import OperationalError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import translation

from apps.accounts.permissions import Role
from apps.dashboard.i18n_tools import build_xliff, parse_xliff, write_mo
from apps.dashboard.templatetags.marketflow import currency
from apps.inventory.models import Category, Product
from apps.sales.models import Invoice, Sale
from config.translations_mk import TRANSLATIONS

User = get_user_model()


class CurrencyFilterTests(TestCase):
    def test_english_uses_dollar_prefix(self):
        with translation.override("en"):
            self.assertEqual(currency(Decimal("1234.5")), "$1,234.50")

    def test_macedonian_uses_denar_suffix(self):
        with translation.override("mk"):
            # The denar has no sub-unit: whole numbers, "." thousands, symbol
            # after. 1234.5 rounds up (HALF_UP) to 1235.
            self.assertEqual(currency(Decimal("1234.5")), "1.235 ден")

    def test_macedonian_rounds_to_whole_denar(self):
        with translation.override("mk"):
            self.assertEqual(currency(Decimal("9.49")), "9 ден")
            self.assertEqual(currency(Decimal("9.50")), "10 ден")
            self.assertEqual(currency(Decimal("0")), "0 ден")


class TranslationCatalogTests(TestCase):
    def test_key_ui_strings_translated(self):
        with translation.override("mk"):
            self.assertEqual(translation.gettext("Dashboard"), "Контролна табла")
            self.assertEqual(translation.gettext("Point of Sale"), "Каса (POS)")
            self.assertEqual(translation.gettext("Cash"), "Готовина")

    def test_placeholder_message_translates(self):
        with translation.override("mk"):
            msg = translation.gettext("Sale %(n)s completed.") % {"n": "S-1"}
            self.assertEqual(msg, "Продажбата S-1 е завршена.")

    def test_every_catalog_string_has_a_translation(self):
        # Guard against accidentally shipping empty translations.
        empty = [k for k, v in TRANSLATIONS.items() if not v.strip()]
        self.assertEqual(empty, [], f"Untranslated catalog keys: {empty}")


class ProductLocalizationTests(TestCase):
    def setUp(self):
        cat = Category.objects.create(name="Dairy", name_mk="Млечни производи")
        self.product = Product.objects.create(
            name="Whole Milk 1L", name_mk="Полномасно млеко 1Л",
            sku="M-1", category=cat,
            cost_price=Decimal("0.90"), sale_price=Decimal("1.49"),
        )

    def test_display_name_follows_language(self):
        with translation.override("mk"):
            self.assertEqual(self.product.display_name, "Полномасно млеко 1Л")
            self.assertEqual(self.product.category.display_name, "Млечни производи")
        with translation.override("en"):
            self.assertEqual(self.product.display_name, "Whole Milk 1L")

    def test_display_name_falls_back_when_translation_blank(self):
        self.product.name_mk = ""
        self.product.save()
        with translation.override("mk"):
            self.assertEqual(self.product.display_name, "Whole Milk 1L")


class XliffRoundTripTests(TestCase):
    def test_xliff_build_and_parse_round_trip(self):
        sample = {"Hello": "Здраво", "Bye": "Чао"}
        xml = build_xliff(sample)
        self.assertIn("<source>Hello</source>", xml)
        self.assertIn("<target state=\"translated\">Здраво</target>", xml)

        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "django.xlf"
            path.write_text(xml, encoding="utf-8")
            parsed = parse_xliff(path)
            self.assertEqual(parsed, sample)

    def test_write_mo_is_loadable_by_gettext(self):
        import gettext as gettext_module
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            mo = Path(tmp) / "django.mo"
            write_mo({"Hello": "Здраво"}, mo)
            with mo.open("rb") as fh:
                cat = gettext_module.GNUTranslations(fh)
            self.assertEqual(cat.gettext("Hello"), "Здраво")


@override_settings(AXES_ENABLED=False)
class DashboardOutstandingAggregateTests(TestCase):
    """The outstanding-invoices KPI must be computed in the database (a single
    aggregate), not by looping every unpaid invoice into Python — so it scales."""

    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(
            "owner", "owner@example.com", "StrongPass123!", role=Role.OWNER
        )
        expected = Decimal("0.00")
        for i in range(50):
            sale = Sale.objects.create(
                status=Sale.Status.COMPLETED, total=Decimal("100.00"), cashier=cls.owner
            )
            # Mix of unpaid and partially paid invoices.
            paid = Decimal("0.00") if i % 2 == 0 else Decimal("40.00")
            Invoice.objects.create(sale=sale, status=Invoice.Status.UNPAID, amount_paid=paid)
            expected += Decimal("100.00") - paid
        # One fully paid invoice that must be excluded from the total.
        paid_sale = Sale.objects.create(
            status=Sale.Status.COMPLETED, total=Decimal("100.00"), cashier=cls.owner
        )
        Invoice.objects.create(
            sale=paid_sale, status=Invoice.Status.PAID, amount_paid=Decimal("100.00")
        )
        cls.expected_due = expected

    def test_outstanding_total_matches_manual_sum(self):
        self.client.force_login(self.owner)
        resp = self.client.get(reverse("dashboard:home"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["kpi_outstanding"], self.expected_due)
        self.assertEqual(resp.context["kpi_outstanding_count"], 50)

    def test_outstanding_query_count_is_bounded(self):
        # Must not grow with the number of outstanding invoices.
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.client.force_login(self.owner)
        with CaptureQueriesContext(connection) as ctx:
            self.client.get(reverse("dashboard:home"))
        self.assertLess(len(ctx.captured_queries), 25)


class LanguageSwitchTests(TestCase):
    def test_set_language_switches_interface(self):
        # The built-in set_language view persists the choice; the next request
        # then renders Macedonian.
        resp = self.client.post("/i18n/setlang/", {"language": "mk", "next": "/accounts/login/"})
        self.assertEqual(resp.status_code, 302)
        page = self.client.get("/accounts/login/")
        self.assertContains(page, "Најави се")


class HealthProbeTests(TestCase):
    """Liveness (`/healthz/`) vs. readiness (`/readyz/`) — the readiness probe
    must actually touch the database so a monitor can tell 'process alive' from
    'can serve traffic'."""

    def test_healthz_is_liveness_only(self):
        # No auth, no DB — just proves the process is up.
        resp = self.client.get(reverse("health"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"status": "ok"})

    def test_readyz_ok_when_database_reachable(self):
        resp = self.client.get(reverse("readiness"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"status": "ok", "database": "ok"})

    def test_readyz_returns_503_when_database_down(self):
        # Simulate the DB pooler being unreachable: the probe must degrade to a
        # 503 (so a load balancer pulls the instance) rather than raising a 500.
        with mock.patch(
            "apps.dashboard.views.connection.cursor",
            side_effect=OperationalError("pooler down"),
        ):
            with self.assertLogs("apps.dashboard.views", level="WARNING"):
                resp = self.client.get(reverse("readiness"))
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.json(), {"status": "unavailable", "database": "down"})

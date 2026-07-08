from decimal import Decimal

from django.test import TestCase
from django.utils import translation

from apps.dashboard.i18n_tools import build_xliff, parse_xliff, write_mo
from apps.dashboard.templatetags.marketflow import currency
from apps.inventory.models import Category, Product
from config.translations_mk import TRANSLATIONS


class CurrencyFilterTests(TestCase):
    def test_english_uses_dollar_prefix(self):
        with translation.override("en"):
            self.assertEqual(currency(Decimal("1234.5")), "$1,234.50")

    def test_macedonian_uses_denar_suffix(self):
        with translation.override("mk"):
            # Macedonian grouping: "." thousands, "," decimals, symbol after.
            self.assertEqual(currency(Decimal("1234.5")), "1.234,50 ден")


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


class LanguageSwitchTests(TestCase):
    def test_set_language_switches_interface(self):
        # The built-in set_language view persists the choice; the next request
        # then renders Macedonian.
        resp = self.client.post("/i18n/setlang/", {"language": "mk", "next": "/accounts/login/"})
        self.assertEqual(resp.status_code, 302)
        page = self.client.get("/accounts/login/")
        self.assertContains(page, "Најави се")

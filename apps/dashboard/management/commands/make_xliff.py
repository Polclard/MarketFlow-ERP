"""Generate the Macedonian XLIFF catalog from the canonical translations module.

    python manage.py make_xliff

Writes ``locale/mk/LC_MESSAGES/django.xlf``. Run ``compile_xliff`` afterwards to
produce the ``.po`` / ``.mo`` that Django loads at runtime.
"""

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.dashboard.i18n_tools import build_xliff
from config.translations_mk import TRANSLATIONS


class Command(BaseCommand):
    help = "Render the Macedonian XLIFF file from config/translations_mk.py."

    def handle(self, *args, **options):
        out = Path(settings.BASE_DIR) / "locale" / "mk" / "LC_MESSAGES" / "django.xlf"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(build_xliff(TRANSLATIONS), encoding="utf-8")
        self.stdout.write(self.style.SUCCESS(
            f"Wrote {len(TRANSLATIONS)} translation units to {out}"
        ))

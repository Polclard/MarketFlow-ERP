"""Compile the Macedonian XLIFF catalog into gettext ``.po`` and ``.mo`` files.

    python manage.py compile_xliff

Reads ``locale/mk/LC_MESSAGES/django.xlf`` (the translation interchange file)
and writes ``django.po`` (human-readable) and ``django.mo`` (what Django loads).
This replaces the gettext ``compilemessages`` step and needs no system tools.
"""

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.dashboard.i18n_tools import build_po, parse_xliff, write_mo


class Command(BaseCommand):
    help = "Compile locale/mk/LC_MESSAGES/django.xlf into django.po and django.mo."

    def add_arguments(self, parser):
        parser.add_argument("--locale", default="mk", help="Locale code (default: mk).")

    def handle(self, *args, **options):
        locale = options["locale"]
        base = Path(settings.BASE_DIR) / "locale" / locale / "LC_MESSAGES"
        xlf = base / "django.xlf"
        if not xlf.exists():
            raise CommandError(
                f"{xlf} not found. Run `manage.py make_xliff` first."
            )

        catalog = parse_xliff(xlf)
        translated = {k: v for k, v in catalog.items() if v}

        (base / "django.po").write_text(build_po(catalog), encoding="utf-8")
        count = write_mo(catalog, base / "django.mo")

        self.stdout.write(self.style.SUCCESS(
            f"Compiled {locale}: {len(translated)}/{len(catalog)} strings translated "
            f"→ {base / 'django.mo'} ({count} entries incl. header)."
        ))

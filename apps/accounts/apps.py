from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounts"
    label = "accounts"
    verbose_name = "Accounts & access control"

    def ready(self):
        # Register signal handlers (audit logging of auth events).
        from . import signals  # noqa: F401

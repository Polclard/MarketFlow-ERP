from django.apps import AppConfig


class DashboardConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.dashboard"
    label = "dashboard"
    verbose_name = "Dashboard"

    def ready(self):
        # Make SQLite's case-insensitive text search (icontains, …) fold case
        # for non-ASCII scripts such as Macedonian Cyrillic. Importing the
        # module connects the connection_created signal; we also patch any
        # connection that was opened before this ran.
        from config import db_search

        db_search.patch_existing_connections()

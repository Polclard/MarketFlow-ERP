"""Root URL configuration for MarketFlow ERP."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.dashboard import views as dashboard_views

# Rename the admin site to avoid advertising it as a generic Django install.
admin.site.site_header = "MarketFlow ERP Administration"
admin.site.site_title = "MarketFlow ERP"
admin.site.index_title = "System administration"

urlpatterns = [
    path("admin/", admin.site.urls),
    # Built-in language switcher (POST language + next).
    path("i18n/", include("django.conf.urls.i18n")),
    path("", include("apps.dashboard.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("inventory/", include("apps.inventory.urls")),
    path("purchasing/", include("apps.purchasing.urls")),
    path("sales/", include("apps.sales.urls")),
    path("reports/", include("apps.reports.urls")),
    path("healthz/", dashboard_views.health_check, name="health"),
    path("readyz/", dashboard_views.readiness_check, name="readiness"),
]

# Custom error handlers.
handler403 = "apps.dashboard.views.error_403"
handler404 = "apps.dashboard.views.error_404"
handler500 = "apps.dashboard.views.error_500"

# Serve user-uploaded media in development only. In production a real web
# server / object store should serve MEDIA_ROOT.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

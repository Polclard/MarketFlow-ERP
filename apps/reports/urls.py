from django.urls import path

from . import views

app_name = "reports"

urlpatterns = [
    path("", views.ReportsIndexView.as_view(), name="index"),
    path("sales/", views.SalesReportView.as_view(), name="sales"),
    path("top-products/", views.TopProductsReportView.as_view(), name="top_products"),
    path("inventory/", views.InventoryReportView.as_view(), name="inventory"),
    path("profit/", views.ProfitReportView.as_view(), name="profit"),
]

from django.urls import path

from . import views

app_name = "sales"

urlpatterns = [
    # Point of sale
    path("pos/", views.POSView.as_view(), name="pos"),
    path("pos/search/", views.ProductSearchView.as_view(), name="product_search"),
    path("pos/customer-search/", views.CustomerSearchView.as_view(), name="customer_search"),
    path("pos/checkout/", views.CheckoutView.as_view(), name="checkout"),

    # Sales history
    path("", views.SaleListView.as_view(), name="sale_list"),
    path("<int:pk>/", views.SaleDetailView.as_view(), name="sale_detail"),
    path("<int:pk>/receipt/", views.SaleReceiptView.as_view(), name="sale_receipt"),
    path("<int:pk>/void/", views.VoidSaleView.as_view(), name="sale_void"),

    # Invoices
    path("invoices/", views.InvoiceListView.as_view(), name="invoice_list"),
    path("invoices/<int:pk>/", views.InvoiceDetailView.as_view(), name="invoice_detail"),
    path("invoices/<int:pk>/pay/", views.RecordPaymentView.as_view(), name="invoice_pay"),

    # Customers
    path("customers/", views.CustomerListView.as_view(), name="customer_list"),
    path("customers/add/", views.CustomerCreateView.as_view(), name="customer_create"),
    path("customers/<int:pk>/", views.CustomerDetailView.as_view(), name="customer_detail"),
    path("customers/<int:pk>/edit/", views.CustomerUpdateView.as_view(), name="customer_update"),
]

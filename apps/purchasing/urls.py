from django.urls import path

from . import views

app_name = "purchasing"

urlpatterns = [
    # Suppliers
    path("suppliers/", views.SupplierListView.as_view(), name="supplier_list"),
    path("suppliers/add/", views.SupplierCreateView.as_view(), name="supplier_create"),
    path("suppliers/<int:pk>/", views.SupplierDetailView.as_view(), name="supplier_detail"),
    path("suppliers/<int:pk>/edit/", views.SupplierUpdateView.as_view(), name="supplier_update"),

    # Product lookup for the purchase-order line-item autocomplete.
    path("products/search/", views.ProductSearchView.as_view(), name="product_search"),

    # Purchase orders
    path("orders/", views.PurchaseOrderListView.as_view(), name="po_list"),
    path("orders/add/", views.PurchaseOrderCreateView.as_view(), name="po_create"),
    path("orders/<int:pk>/", views.PurchaseOrderDetailView.as_view(), name="po_detail"),
    path("orders/<int:pk>/edit/", views.PurchaseOrderUpdateView.as_view(), name="po_update"),
    path("orders/<int:pk>/order/", views.PurchaseOrderMarkOrderedView.as_view(), name="po_order"),
    path("orders/<int:pk>/receive/", views.PurchaseOrderReceiveView.as_view(), name="po_receive"),
    path("orders/<int:pk>/cancel/", views.PurchaseOrderCancelView.as_view(), name="po_cancel"),
]

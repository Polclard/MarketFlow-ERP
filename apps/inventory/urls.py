from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    # Products
    path("", views.ProductListView.as_view(), name="product_list"),
    path("products/add/", views.ProductCreateView.as_view(), name="product_create"),
    path("products/<int:pk>/", views.ProductDetailView.as_view(), name="product_detail"),
    path("products/<int:pk>/edit/", views.ProductUpdateView.as_view(), name="product_update"),
    path("products/<int:pk>/toggle/", views.ProductToggleActiveView.as_view(), name="product_toggle"),
    path("products/<int:pk>/adjust/", views.StockAdjustView.as_view(), name="stock_adjust"),

    # Categories
    path("categories/", views.CategoryListView.as_view(), name="category_list"),
    path("categories/add/", views.CategoryCreateView.as_view(), name="category_create"),
    path("categories/<int:pk>/edit/", views.CategoryUpdateView.as_view(), name="category_update"),
]

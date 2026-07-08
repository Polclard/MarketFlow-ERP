from django.contrib import admin

from .models import Category, Product, StockMovement


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "name", "sku", "category", "sale_price",
        "quantity_in_stock", "reorder_level", "is_active",
    )
    list_filter = ("is_active", "category", "unit")
    search_fields = ("name", "sku", "barcode")
    autocomplete_fields = ("category",)
    readonly_fields = ("quantity_in_stock", "created_at", "updated_at", "created_by")


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = (
        "created_at", "product", "movement_type",
        "quantity", "stock_after", "reference", "created_by",
    )
    list_filter = ("movement_type", "created_at")
    search_fields = ("product__name", "product__sku", "reference", "reason")
    readonly_fields = [f.name for f in StockMovement._meta.fields]
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

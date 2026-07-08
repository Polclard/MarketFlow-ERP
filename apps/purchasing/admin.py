from django.contrib import admin

from .models import PurchaseOrder, PurchaseOrderItem, Supplier


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("name", "contact_person", "email", "phone", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "contact_person", "email")


class PurchaseOrderItemInline(admin.TabularInline):
    model = PurchaseOrderItem
    extra = 0
    autocomplete_fields = ("product",)


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = ("number", "supplier", "status", "order_date", "total", "created_by")
    list_filter = ("status", "order_date")
    search_fields = ("number", "supplier__name")
    date_hierarchy = "order_date"
    inlines = [PurchaseOrderItemInline]
    readonly_fields = ("number", "subtotal", "total", "received_at", "received_by")

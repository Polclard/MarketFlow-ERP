from django.contrib import admin

from .models import Customer, Invoice, Payment, Sale, SaleItem


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("name", "card_number", "loyalty_points", "email", "phone", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "email", "phone", "card_number")
    readonly_fields = ("card_number",)


class SaleItemInline(admin.TabularInline):
    model = SaleItem
    extra = 0
    readonly_fields = [f.name for f in SaleItem._meta.fields if f.name != "id"]
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = ("number", "created_at", "cashier", "customer",
                    "total", "payment_method", "status")
    list_filter = ("status", "payment_method", "created_at")
    search_fields = ("number", "customer__name")
    date_hierarchy = "created_at"
    inlines = [SaleItemInline]
    readonly_fields = [
        "number", "subtotal", "tax_total", "discount_total", "total",
        "amount_tendered", "change_due", "created_at",
        "voided_at", "voided_by", "void_reason",
    ]

    def has_delete_permission(self, request, obj=None):
        # Sales are financial records: void them, never delete.
        return False


class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0
    readonly_fields = ("amount", "method", "reference", "received_by", "created_at")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("number", "sale", "status", "amount_paid", "issued_at")
    list_filter = ("status", "issued_at")
    search_fields = ("number", "billing_name")
    inlines = [PaymentInline]
    readonly_fields = ("number", "sale", "issued_at")

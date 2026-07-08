from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views.generic import (
    CreateView,
    DetailView,
    ListView,
    UpdateView,
    View,
)
from django.views.generic.edit import FormView

from apps.accounts.audit import log_action
from apps.accounts.mixins import CapabilityRequiredMixin
from apps.accounts.models import AuditLog
from apps.accounts.permissions import Capability

from .forms import CategoryForm, ProductForm, StockAdjustmentForm
from .models import Category, Product
from .services import adjust_stock


# --- Categories ------------------------------------------------------------
class CategoryListView(CapabilityRequiredMixin, ListView):
    required_capability = Capability.MANAGE_INVENTORY
    model = Category
    template_name = "inventory/category_list.html"
    context_object_name = "categories"


class CategoryCreateView(CapabilityRequiredMixin, CreateView):
    required_capability = Capability.MANAGE_INVENTORY
    model = Category
    form_class = CategoryForm
    template_name = "inventory/category_form.html"
    success_url = reverse_lazy("inventory:category_list")

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(AuditLog.Action.CREATE, request=self.request,
                   target=f"category:{self.object.name}")
        messages.success(self.request, "Category created.")
        return response


class CategoryUpdateView(CapabilityRequiredMixin, UpdateView):
    required_capability = Capability.MANAGE_INVENTORY
    model = Category
    form_class = CategoryForm
    template_name = "inventory/category_form.html"
    success_url = reverse_lazy("inventory:category_list")

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(AuditLog.Action.UPDATE, request=self.request,
                   target=f"category:{self.object.name}")
        messages.success(self.request, "Category updated.")
        return response


# --- Products --------------------------------------------------------------
class ProductListView(CapabilityRequiredMixin, ListView):
    required_capability = Capability.VIEW_INVENTORY
    model = Product
    template_name = "inventory/product_list.html"
    context_object_name = "products"
    paginate_by = 25

    def get_queryset(self):
        qs = Product.objects.select_related("category")
        search = self.request.GET.get("q", "").strip()
        category = self.request.GET.get("category", "").strip()
        low = self.request.GET.get("low", "")

        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(sku__icontains=search)
                | Q(barcode__icontains=search)
            )
        if category.isdigit():
            qs = qs.filter(category_id=int(category))
        if low == "1":
            qs = qs.low_stock()
        return qs.order_by("name")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["categories"] = Category.objects.filter(is_active=True)
        ctx["search"] = self.request.GET.get("q", "")
        ctx["selected_category"] = self.request.GET.get("category", "")
        ctx["low_only"] = self.request.GET.get("low", "") == "1"
        ctx["can_manage"] = self.request.user.has_capability(Capability.MANAGE_INVENTORY)
        ctx["can_adjust"] = self.request.user.has_capability(Capability.ADJUST_STOCK)
        return ctx


class ProductDetailView(CapabilityRequiredMixin, DetailView):
    required_capability = Capability.VIEW_INVENTORY
    model = Product
    template_name = "inventory/product_detail.html"
    context_object_name = "product"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["movements"] = self.object.movements.select_related("created_by")[:50]
        ctx["can_manage"] = self.request.user.has_capability(Capability.MANAGE_INVENTORY)
        ctx["can_adjust"] = self.request.user.has_capability(Capability.ADJUST_STOCK)
        return ctx


class ProductCreateView(CapabilityRequiredMixin, CreateView):
    required_capability = Capability.MANAGE_INVENTORY
    model = Product
    form_class = ProductForm
    template_name = "inventory/product_form.html"

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        response = super().form_valid(form)
        log_action(AuditLog.Action.CREATE, request=self.request,
                   target=f"product:{self.object.sku}",
                   detail=f"Created product “{self.object.name}”.")
        messages.success(self.request, f"Product “{self.object.name}” created.")
        return response

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["title"] = "Add product"
        return ctx


class ProductUpdateView(CapabilityRequiredMixin, UpdateView):
    required_capability = Capability.MANAGE_INVENTORY
    model = Product
    form_class = ProductForm
    template_name = "inventory/product_form.html"

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(AuditLog.Action.UPDATE, request=self.request,
                   target=f"product:{self.object.sku}")
        messages.success(self.request, f"Product “{self.object.name}” updated.")
        return response

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["title"] = f"Edit {self.object.name}"
        return ctx


class ProductToggleActiveView(CapabilityRequiredMixin, View):
    """Soft-activate/deactivate a product (never hard-delete: preserves history)."""

    required_capability = Capability.MANAGE_INVENTORY

    def post(self, request, pk):
        product = get_object_or_404(Product, pk=pk)
        product.is_active = not product.is_active
        product.save(update_fields=["is_active", "updated_at"])
        state = "activated" if product.is_active else "deactivated"
        log_action(AuditLog.Action.UPDATE, request=request,
                   target=f"product:{product.sku}", detail=f"Product {state}.")
        messages.success(request, f"Product “{product.name}” {state}.")
        return redirect("inventory:product_detail", pk=pk)


class StockAdjustView(CapabilityRequiredMixin, FormView):
    required_capability = Capability.ADJUST_STOCK
    form_class = StockAdjustmentForm
    template_name = "inventory/stock_adjust.html"

    def dispatch(self, request, *args, **kwargs):
        self.product = get_object_or_404(Product, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["product"] = self.product
        return ctx

    def form_valid(self, form):
        counted = form.cleaned_data["counted_quantity"]
        reason = form.cleaned_data["reason"]
        movement = adjust_stock(
            self.product, counted, reason=reason, user=self.request.user
        )
        if movement is None:
            messages.info(self.request, "No change — counted quantity matched stock.")
        else:
            log_action(
                AuditLog.Action.STOCK_ADJUST,
                request=self.request,
                target=f"product:{self.product.sku}",
                detail=f"Adjusted to {counted} ({reason}).",
            )
            messages.success(
                self.request,
                f"Stock for “{self.product.name}” set to {counted}.",
            )
        return redirect("inventory:product_detail", pk=self.product.pk)

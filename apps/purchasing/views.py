from django.contrib import messages
from django.utils.translation import gettext as _
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views.generic import CreateView, DetailView, ListView, UpdateView, View

from apps.accounts.audit import log_action
from apps.accounts.mixins import CapabilityRequiredMixin
from apps.accounts.models import AuditLog
from apps.accounts.permissions import Capability
from apps.inventory.models import Product

from .forms import (
    PurchaseOrderForm,
    PurchaseOrderItemFormSet,
    SupplierForm,
)
from .models import PurchaseOrder, Supplier
from .services import cancel_purchase_order, receive_purchase_order


class ProductSearchView(CapabilityRequiredMixin, View):
    """JSON product lookup for the purchase-order line-item autocomplete.

    Returns at most 20 matches so the picker never loads the whole catalogue
    into the page, however many products exist.
    """

    required_capability = Capability.VIEW_PURCHASING

    def get(self, request):
        term = request.GET.get("q", "").strip()
        results = []
        if term:
            qs = (
                Product.objects.filter(is_active=True)
                .filter(
                    Q(name__icontains=term)
                    | Q(name_mk__icontains=term)
                    | Q(sku__icontains=term)
                    | Q(barcode__icontains=term)
                )
                .order_by("name")[:20]
            )
            for p in qs:
                results.append(
                    {
                        "id": p.pk,
                        "text": f"{p.display_name} ({p.sku})",
                        "image": p.image.url if p.image else "",
                    }
                )
        return JsonResponse({"results": results})


# --- Suppliers -------------------------------------------------------------
class SupplierListView(CapabilityRequiredMixin, ListView):
    required_capability = Capability.VIEW_PURCHASING
    model = Supplier
    template_name = "purchasing/supplier_list.html"
    context_object_name = "suppliers"
    paginate_by = 25

    def get_queryset(self):
        qs = Supplier.objects.all()
        search = self.request.GET.get("q", "").strip()
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(contact_person__icontains=search)
                | Q(email__icontains=search)
            )
        return qs.order_by("name")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["search"] = self.request.GET.get("q", "")
        ctx["can_manage"] = self.request.user.has_capability(Capability.MANAGE_SUPPLIERS)
        return ctx


class SupplierDetailView(CapabilityRequiredMixin, DetailView):
    required_capability = Capability.VIEW_PURCHASING
    model = Supplier
    template_name = "purchasing/supplier_detail.html"
    context_object_name = "supplier"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["orders"] = self.object.purchase_orders.all()[:20]
        ctx["can_manage"] = self.request.user.has_capability(Capability.MANAGE_SUPPLIERS)
        return ctx


class SupplierCreateView(CapabilityRequiredMixin, CreateView):
    required_capability = Capability.MANAGE_SUPPLIERS
    model = Supplier
    form_class = SupplierForm
    template_name = "purchasing/supplier_form.html"

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(AuditLog.Action.CREATE, request=self.request,
                   target=f"supplier:{self.object.name}")
        messages.success(self.request, _("Supplier created."))
        return response

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["title"] = _("Add supplier")
        return ctx


class SupplierUpdateView(CapabilityRequiredMixin, UpdateView):
    required_capability = Capability.MANAGE_SUPPLIERS
    model = Supplier
    form_class = SupplierForm
    template_name = "purchasing/supplier_form.html"

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(AuditLog.Action.UPDATE, request=self.request,
                   target=f"supplier:{self.object.name}")
        messages.success(self.request, _("Supplier updated."))
        return response

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["title"] = _("Edit %(n)s") % {"n": self.object.name}
        return ctx


# --- Purchase orders -------------------------------------------------------
class PurchaseOrderListView(CapabilityRequiredMixin, ListView):
    required_capability = Capability.VIEW_PURCHASING
    model = PurchaseOrder
    template_name = "purchasing/po_list.html"
    context_object_name = "orders"
    paginate_by = 25

    def get_queryset(self):
        qs = PurchaseOrder.objects.select_related("supplier")
        status = self.request.GET.get("status", "").strip()
        if status:
            qs = qs.filter(status=status)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["status_choices"] = PurchaseOrder.Status.choices
        ctx["selected_status"] = self.request.GET.get("status", "")
        ctx["can_manage"] = self.request.user.has_capability(Capability.MANAGE_PURCHASES)
        return ctx


class PurchaseOrderDetailView(CapabilityRequiredMixin, DetailView):
    required_capability = Capability.VIEW_PURCHASING
    model = PurchaseOrder
    template_name = "purchasing/po_detail.html"
    context_object_name = "order"

    def get_queryset(self):
        return PurchaseOrder.objects.select_related("supplier", "created_by")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["items"] = self.object.items.select_related("product")
        ctx["can_manage"] = self.request.user.has_capability(Capability.MANAGE_PURCHASES)
        return ctx


class _PurchaseOrderFormMixin:
    """Shared logic for creating/editing a PO with its line-item formset."""

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        if "formset" not in ctx:
            ctx["formset"] = PurchaseOrderItemFormSet(instance=self.object)
        return ctx


class PurchaseOrderCreateView(CapabilityRequiredMixin, _PurchaseOrderFormMixin, CreateView):
    required_capability = Capability.MANAGE_PURCHASES
    model = PurchaseOrder
    form_class = PurchaseOrderForm
    template_name = "purchasing/po_form.html"
    object = None

    def post(self, request, *args, **kwargs):
        self.object = None
        form = self.get_form()
        formset = PurchaseOrderItemFormSet(request.POST)
        if form.is_valid() and formset.is_valid():
            return self._save(form, formset)
        return self.render_to_response(
            self.get_context_data(form=form, formset=formset)
        )

    @transaction.atomic
    def _save(self, form, formset):
        form.instance.created_by = self.request.user
        self.object = form.save()
        formset.instance = self.object
        formset.save()
        self.object.recalculate_totals()
        log_action(AuditLog.Action.CREATE, request=self.request,
                   target=f"po:{self.object.number}",
                   detail=f"Created purchase order for {self.object.supplier.name}.")
        messages.success(self.request, _("Purchase order %(n)s created.") % {"n": self.object.number})
        return redirect(self.object.get_absolute_url())

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["title"] = _("New purchase order")
        return ctx


class PurchaseOrderUpdateView(CapabilityRequiredMixin, _PurchaseOrderFormMixin, UpdateView):
    required_capability = Capability.MANAGE_PURCHASES
    model = PurchaseOrder
    form_class = PurchaseOrderForm
    template_name = "purchasing/po_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.object = self.get_object()
        if not self.object.is_editable:
            messages.error(request, _("Only draft purchase orders can be edited."))
            return redirect(self.object.get_absolute_url())
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        form = self.get_form()
        formset = PurchaseOrderItemFormSet(request.POST, instance=self.object)
        if form.is_valid() and formset.is_valid():
            return self._save(form, formset)
        return self.render_to_response(
            self.get_context_data(form=form, formset=formset)
        )

    @transaction.atomic
    def _save(self, form, formset):
        self.object = form.save()
        formset.save()
        self.object.recalculate_totals()
        log_action(AuditLog.Action.UPDATE, request=self.request,
                   target=f"po:{self.object.number}")
        messages.success(self.request, _("Purchase order %(n)s updated.") % {"n": self.object.number})
        return redirect(self.object.get_absolute_url())

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        if "formset" not in ctx:
            ctx["formset"] = PurchaseOrderItemFormSet(instance=self.object)
        ctx["title"] = _("Edit %(n)s") % {"n": self.object.number}
        return ctx


class PurchaseOrderReceiveView(CapabilityRequiredMixin, View):
    required_capability = Capability.MANAGE_PURCHASES

    def post(self, request, pk):
        po = get_object_or_404(PurchaseOrder, pk=pk)
        try:
            receive_purchase_order(po, user=request.user)
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
            return redirect(po.get_absolute_url())
        log_action(AuditLog.Action.PO_RECEIVE, request=request,
                   target=f"po:{po.number}",
                   detail="Stock received into inventory.")
        messages.success(request, _("Purchase order %(n)s received into stock.") % {"n": po.number})
        return redirect(po.get_absolute_url())


class PurchaseOrderCancelView(CapabilityRequiredMixin, View):
    required_capability = Capability.MANAGE_PURCHASES

    def post(self, request, pk):
        po = get_object_or_404(PurchaseOrder, pk=pk)
        try:
            cancel_purchase_order(po, user=request.user)
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
            return redirect(po.get_absolute_url())
        log_action(AuditLog.Action.UPDATE, request=request,
                   target=f"po:{po.number}", detail="Purchase order cancelled.")
        messages.success(request, _("Purchase order %(n)s cancelled.") % {"n": po.number})
        return redirect(po.get_absolute_url())


class PurchaseOrderMarkOrderedView(CapabilityRequiredMixin, View):
    required_capability = Capability.MANAGE_PURCHASES

    def post(self, request, pk):
        po = get_object_or_404(PurchaseOrder, pk=pk)
        if po.status != PurchaseOrder.Status.DRAFT:
            messages.error(request, _("Only draft orders can be marked as ordered."))
        elif not po.items.exists():
            messages.error(request, _("Add at least one item before ordering."))
        else:
            po.status = PurchaseOrder.Status.ORDERED
            po.save(update_fields=["status", "updated_at"])
            log_action(AuditLog.Action.UPDATE, request=request,
                       target=f"po:{po.number}", detail="Marked as ordered.")
            messages.success(request, _("Purchase order %(n)s marked as ordered.") % {"n": po.number})
        return redirect(po.get_absolute_url())

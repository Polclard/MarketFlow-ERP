import json

from django.contrib import messages
from django.utils.translation import gettext as _
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DetailView, ListView, UpdateView, View

from apps.accounts.audit import log_action
from apps.accounts.decorators import capability_required
from apps.accounts.mixins import CapabilityRequiredMixin
from apps.accounts.models import AuditLog
from apps.accounts.permissions import Capability
from apps.inventory.models import Product

from .forms import CheckoutForm, CustomerForm, PaymentForm, VoidSaleForm
from .models import Customer, Invoice, Sale
from .services import SaleError, create_sale, record_payment, void_sale


# --- Point of sale ---------------------------------------------------------
class POSView(CapabilityRequiredMixin, View):
    required_capability = Capability.PROCESS_SALES
    template_name = "sales/pos.html"

    def get(self, request):
        return render(
            request,
            self.template_name,
            {
                "checkout_form": CheckoutForm(),
                "payment_methods": Sale.PaymentMethod.choices,
                # Translated strings the POS JavaScript needs at runtime.
                # ``{qty}`` / ``{name}`` are substituted client-side.
                "pos_i18n": {
                    "add": _("Add"),
                    "remove": _("Remove"),
                    "noMatches": _("No matching products."),
                    "searchFailed": _("Search failed. Try again."),
                    "outOfStock": _("{name} is out of stock."),
                    "onlyOf": _("Only {qty} of {name} in stock."),
                    "only": _("Only {qty} in stock."),
                    "addFirst": _("Add at least one product before completing the sale."),
                    "inStock": _("in stock"),
                },
            },
        )


@method_decorator(capability_required(Capability.PROCESS_SALES), name="dispatch")
class ProductSearchView(View):
    """JSON product lookup for the POS (name / SKU / barcode)."""

    def get(self, request):
        term = request.GET.get("q", "").strip()
        results = []
        if term:
            qs = (
                Product.objects.active()
                .filter(
                    Q(name__icontains=term)
                    | Q(name_mk__icontains=term)
                    | Q(sku__iexact=term)
                    | Q(barcode__iexact=term)
                )
                .select_related("category")[:20]
            )
            for p in qs:
                results.append(
                    {
                        "id": p.pk,
                        "name": p.display_name,
                        "sku": p.sku,
                        "barcode": p.barcode or "",
                        "unit": p.get_unit_display(),
                        "price": str(p.sale_price),
                        "tax_rate": str(p.tax_rate),
                        "stock": str(p.quantity_in_stock),
                    }
                )
        return JsonResponse({"results": results})


@method_decorator(capability_required(Capability.PROCESS_SALES), name="dispatch")
class CustomerSearchView(View):
    """JSON customer lookup for the POS customer autocomplete.

    Returns at most 20 matches so the POS never renders the whole customer
    base into the page, however many customers exist.
    """

    def get(self, request):
        term = request.GET.get("q", "").strip()
        results = []
        if term:
            qs = (
                Customer.objects.filter(is_active=True)
                .filter(
                    Q(name__icontains=term)
                    | Q(email__icontains=term)
                    | Q(phone__icontains=term)
                )
                .order_by("name")[:20]
            )
            for cust in qs:
                label = cust.name
                if cust.phone:
                    label = f"{cust.name} · {cust.phone}"
                results.append({"id": cust.pk, "text": label})
        return JsonResponse({"results": results})


@method_decorator(capability_required(Capability.PROCESS_SALES), name="dispatch")
@method_decorator(require_POST, name="dispatch")
class CheckoutView(View):
    """Process a POS checkout and create the sale + invoice."""

    def post(self, request):
        form = CheckoutForm(request.POST)
        cart = self._parse_cart(request.POST.get("cart", ""))

        if cart is None:
            messages.error(request, _("The cart data was invalid. Please try again."))
            return redirect("sales:pos")
        if not form.is_valid():
            messages.error(request, _("Please correct the payment details and retry."))
            return redirect("sales:pos")

        try:
            sale = create_sale(
                cashier=request.user,
                lines=cart,
                payment_method=form.cleaned_data["payment_method"],
                amount_tendered=form.cleaned_data["amount_tendered"],
                discount_total=form.cleaned_data["discount_total"],
                customer=form.cleaned_data.get("customer"),
                due_date=form.cleaned_data.get("due_date"),
            )
        except (SaleError, ValidationError) as exc:
            messages.error(request, "; ".join(exc.messages))
            return redirect("sales:pos")

        log_action(
            AuditLog.Action.SALE,
            request=request,
            target=f"sale:{sale.number}",
            detail=f"Total {sale.total}, {sale.total_items} line(s).",
        )
        messages.success(request, _("Sale %(n)s completed.") % {"n": sale.number})
        return redirect("sales:sale_receipt", pk=sale.pk)

    @staticmethod
    def _parse_cart(raw):
        """Safely parse the JSON cart. Returns a list of lines or None."""
        if not raw:
            return None
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return None
        if not isinstance(data, list) or not data:
            return None
        lines = []
        for entry in data:
            if not isinstance(entry, dict):
                return None
            if "product_id" not in entry or "quantity" not in entry:
                return None
            lines.append(
                {"product_id": entry["product_id"], "quantity": entry["quantity"]}
            )
        return lines


# --- Sales history ---------------------------------------------------------
class SaleListView(CapabilityRequiredMixin, ListView):
    required_capability = Capability.VIEW_SALES
    model = Sale
    template_name = "sales/sale_list.html"
    context_object_name = "sales"
    paginate_by = 25

    def get_queryset(self):
        qs = Sale.objects.select_related("cashier", "customer")
        search = self.request.GET.get("q", "").strip()
        status = self.request.GET.get("status", "").strip()
        if search:
            qs = qs.filter(Q(number__icontains=search) | Q(customer__name__icontains=search))
        if status:
            qs = qs.filter(status=status)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["search"] = self.request.GET.get("q", "")
        ctx["status_choices"] = Sale.Status.choices
        ctx["selected_status"] = self.request.GET.get("status", "")
        ctx["can_void"] = self.request.user.has_capability(Capability.VOID_SALES)
        return ctx


class SaleDetailView(CapabilityRequiredMixin, DetailView):
    required_capability = Capability.VIEW_SALES
    model = Sale
    template_name = "sales/sale_detail.html"
    context_object_name = "sale"

    def get_queryset(self):
        return Sale.objects.select_related("cashier", "customer", "voided_by")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["items"] = self.object.items.select_related("product")
        ctx["invoice"] = getattr(self.object, "invoice", None)
        ctx["can_void"] = self.request.user.has_capability(Capability.VOID_SALES)
        ctx["void_form"] = VoidSaleForm()
        return ctx


class SaleReceiptView(CapabilityRequiredMixin, DetailView):
    """Printable receipt (also reachable right after checkout)."""

    required_capability = Capability.VIEW_SALES
    model = Sale
    template_name = "sales/receipt.html"
    context_object_name = "sale"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["items"] = self.object.items.select_related("product")
        ctx["invoice"] = getattr(self.object, "invoice", None)
        return ctx


class VoidSaleView(CapabilityRequiredMixin, View):
    required_capability = Capability.VOID_SALES

    def post(self, request, pk):
        sale = get_object_or_404(Sale, pk=pk)
        form = VoidSaleForm(request.POST)
        if not form.is_valid():
            messages.error(request, _("A reason is required to void a sale."))
            return redirect("sales:sale_detail", pk=pk)
        try:
            void_sale(sale, user=request.user, reason=form.cleaned_data["reason"])
        except (SaleError, ValidationError) as exc:
            messages.error(request, "; ".join(exc.messages))
            return redirect("sales:sale_detail", pk=pk)
        log_action(
            AuditLog.Action.SALE_VOID,
            request=request,
            target=f"sale:{sale.number}",
            detail=form.cleaned_data["reason"],
        )
        messages.success(request, _("Sale %(n)s voided and stock restored.") % {"n": sale.number})
        return redirect("sales:sale_detail", pk=pk)


# --- Invoices --------------------------------------------------------------
class InvoiceListView(CapabilityRequiredMixin, ListView):
    required_capability = Capability.VIEW_INVOICES
    model = Invoice
    template_name = "sales/invoice_list.html"
    context_object_name = "invoices"
    paginate_by = 25

    def get_queryset(self):
        qs = Invoice.objects.select_related("sale", "sale__customer")
        status = self.request.GET.get("status", "").strip()
        search = self.request.GET.get("q", "").strip()
        if status:
            qs = qs.filter(status=status)
        if search:
            qs = qs.filter(Q(number__icontains=search) | Q(billing_name__icontains=search))
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["status_choices"] = Invoice.Status.choices
        ctx["selected_status"] = self.request.GET.get("status", "")
        ctx["search"] = self.request.GET.get("q", "")
        return ctx


class InvoiceDetailView(CapabilityRequiredMixin, DetailView):
    required_capability = Capability.VIEW_INVOICES
    model = Invoice
    template_name = "sales/invoice_detail.html"
    context_object_name = "invoice"

    def get_queryset(self):
        return Invoice.objects.select_related("sale", "sale__customer", "sale__cashier")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["items"] = self.object.sale.items.select_related("product")
        ctx["payments"] = self.object.payments.select_related("received_by")
        ctx["can_manage"] = self.request.user.has_capability(Capability.MANAGE_INVOICES)
        ctx["payment_form"] = PaymentForm(initial={"amount": self.object.balance_due})
        return ctx


class RecordPaymentView(CapabilityRequiredMixin, View):
    required_capability = Capability.MANAGE_INVOICES

    def post(self, request, pk):
        invoice = get_object_or_404(Invoice, pk=pk)
        form = PaymentForm(request.POST)
        if not form.is_valid():
            messages.error(request, _("Please enter a valid payment amount."))
            return redirect("sales:invoice_detail", pk=pk)
        try:
            record_payment(
                invoice,
                amount=form.cleaned_data["amount"],
                method=form.cleaned_data["method"],
                reference=form.cleaned_data.get("reference", ""),
                user=request.user,
            )
        except (SaleError, ValidationError) as exc:
            messages.error(request, "; ".join(exc.messages))
            return redirect("sales:invoice_detail", pk=pk)
        log_action(
            AuditLog.Action.PAYMENT,
            request=request,
            target=f"invoice:{invoice.number}",
            detail=f"Recorded payment of {form.cleaned_data['amount']}.",
        )
        messages.success(request, _("Payment recorded."))
        return redirect("sales:invoice_detail", pk=pk)


# --- Customers -------------------------------------------------------------
class CustomerListView(CapabilityRequiredMixin, ListView):
    required_capability = Capability.MANAGE_CUSTOMERS
    model = Customer
    template_name = "sales/customer_list.html"
    context_object_name = "customers"
    paginate_by = 25

    def get_queryset(self):
        qs = Customer.objects.all()
        search = self.request.GET.get("q", "").strip()
        if search:
            qs = qs.filter(Q(name__icontains=search) | Q(email__icontains=search)
                           | Q(phone__icontains=search))
        return qs.order_by("name")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["search"] = self.request.GET.get("q", "")
        return ctx


class CustomerDetailView(CapabilityRequiredMixin, DetailView):
    required_capability = Capability.MANAGE_CUSTOMERS
    model = Customer
    template_name = "sales/customer_detail.html"
    context_object_name = "customer"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["sales"] = self.object.sales.all()[:20]
        return ctx


class CustomerCreateView(CapabilityRequiredMixin, CreateView):
    required_capability = Capability.MANAGE_CUSTOMERS
    model = Customer
    form_class = CustomerForm
    template_name = "sales/customer_form.html"
    success_url = reverse_lazy("sales:customer_list")

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(AuditLog.Action.CREATE, request=self.request,
                   target=f"customer:{self.object.name}")
        messages.success(self.request, _("Customer created."))
        return response

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["title"] = _("Add customer")
        return ctx


class CustomerUpdateView(CapabilityRequiredMixin, UpdateView):
    required_capability = Capability.MANAGE_CUSTOMERS
    model = Customer
    form_class = CustomerForm
    template_name = "sales/customer_form.html"
    success_url = reverse_lazy("sales:customer_list")

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(AuditLog.Action.UPDATE, request=self.request,
                   target=f"customer:{self.object.name}")
        messages.success(self.request, _("Customer updated."))
        return response

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["title"] = _("Edit %(n)s") % {"n": self.object.name}
        return ctx

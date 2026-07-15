import json

from django.contrib import messages
from django.utils.translation import gettext as _
from django.core.exceptions import PermissionDenied, ValidationError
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

from .forms import (
    CashMovementForm,
    CheckoutForm,
    CloseShiftForm,
    CustomerForm,
    OpenShiftForm,
    PaymentForm,
    ReturnSaleForm,
    VoidSaleForm,
)
from .models import CashDrawerShift, Customer, Invoice, Sale, SaleReturn
from .services import (
    SaleError,
    close_shift,
    compute_shift_summary,
    create_return,
    create_sale,
    open_shift,
    record_cash_movement,
    record_payment,
    void_sale,
)


# --- Point of sale ---------------------------------------------------------
class POSView(CapabilityRequiredMixin, View):
    required_capability = Capability.PROCESS_SALES
    template_name = "sales/pos.html"

    def get(self, request):
        # Points balance per active customer, so the POS can offer redemption
        # (and cap it at the card's balance) the moment a customer is picked.
        customer_points = {
            str(pk): points
            for pk, points in Customer.objects.filter(is_active=True).values_list(
                "pk", "loyalty_points"
            )
        }
        return render(
            request,
            self.template_name,
            {
                "checkout_form": CheckoutForm(),
                "payment_methods": Sale.PaymentMethod.choices,
                "customer_points": customer_points,
                # The cashier's open till session (if any), so the POS can show
                # drawer status and prompt to open one. Purely informational —
                # a sale never requires an open shift.
                "current_shift": CashDrawerShift.open_for(request.user),
                "can_manage_drawer": request.user.has_capability(
                    Capability.MANAGE_CASH_DRAWER
                ),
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
                    "pointsAvailable": _("{points} points on card (1 point = 1 денар)"),
                    "pointsNone": _("This customer has no store-card points."),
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
                        "image_url": p.image.url if p.image else "",
                    }
                )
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
                points_redeemed=form.cleaned_data.get("points_redeemed") or 0,
                # Attribute the sale to the cashier's open drawer, if one is
                # open, so the till session can reconcile its cash.
                shift=CashDrawerShift.open_for(request.user),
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
        # Returns / credit notes. The VOID_SALES capability also covers refunds
        # (see its definition), so it gates the return flow too.
        ctx["returns"] = self.object.returns.select_related("processed_by")
        can_refund = ctx["can_void"] and not self.object.is_voided
        ctx["can_refund"] = can_refund
        if can_refund:
            ctx["return_form"] = ReturnSaleForm(sale=self.object)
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


class ReturnSaleView(CapabilityRequiredMixin, View):
    """Process a partial return / refund and issue a linked credit note."""

    # Refunding a completed sale is part of the "cancel/refund" capability.
    required_capability = Capability.VOID_SALES

    def post(self, request, pk):
        sale = get_object_or_404(Sale, pk=pk)
        form = ReturnSaleForm(request.POST, sale=sale)
        if not form.is_valid():
            errors = "; ".join(e for errs in form.errors.values() for e in errs)
            messages.error(request, errors or _("Please correct the return details."))
            return redirect("sales:sale_detail", pk=pk)
        try:
            sale_return = create_return(
                sale,
                user=request.user,
                lines=form.return_lines,
                refund_method=form.cleaned_data["refund_method"],
                reason=form.cleaned_data["reason"],
                # Attribute the refund to the cashier's open drawer, if any, so
                # a cash refund is reflected in the till's Z report.
                shift=CashDrawerShift.open_for(request.user),
            )
        except (SaleError, ValidationError) as exc:
            messages.error(request, "; ".join(exc.messages))
            return redirect("sales:sale_detail", pk=pk)
        log_action(
            AuditLog.Action.SALE_RETURN,
            request=request,
            target=f"sale:{sale.number}",
            detail=_("Credit note %(cn)s: refunded %(amt)s via %(method)s.")
            % {
                "cn": sale_return.number,
                "amt": sale_return.total,
                "method": sale_return.get_refund_method_display(),
            },
        )
        messages.success(
            request,
            _("Return processed. Credit note %(n)s issued.") % {"n": sale_return.number},
        )
        return redirect("sales:return_detail", pk=sale_return.pk)


class SaleReturnDetailView(CapabilityRequiredMixin, DetailView):
    """The credit note document for a processed return."""

    required_capability = Capability.VIEW_SALES
    model = SaleReturn
    template_name = "sales/credit_note.html"
    context_object_name = "sale_return"

    def get_queryset(self):
        return SaleReturn.objects.select_related(
            "sale", "sale__customer", "processed_by"
        )

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["items"] = self.object.items.select_related("product")
        ctx["sale"] = self.object.sale
        return ctx


# --- Cash drawer / till sessions -------------------------------------------
def _can_manage_shift(user, shift) -> bool:
    """A user may mutate a shift if it's theirs, or they oversee cash reports."""
    return shift.cashier_id == user.pk or user.has_capability(
        Capability.VIEW_CASH_REPORTS
    )


class ShiftListView(CapabilityRequiredMixin, ListView):
    required_capabilities = (
        Capability.MANAGE_CASH_DRAWER,
        Capability.VIEW_CASH_REPORTS,
    )
    require_all = False
    model = CashDrawerShift
    template_name = "sales/shift_list.html"
    context_object_name = "shifts"
    paginate_by = 25

    def _sees_all(self) -> bool:
        return self.request.user.has_capability(Capability.VIEW_CASH_REPORTS)

    def get_queryset(self):
        qs = CashDrawerShift.objects.select_related("cashier")
        # Cashiers see only their own drawers; oversight roles see everyone's.
        if not self._sees_all():
            qs = qs.filter(cashier=self.request.user)
        status = self.request.GET.get("status", "").strip()
        if status:
            qs = qs.filter(status=status)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["status_choices"] = CashDrawerShift.Status.choices
        ctx["selected_status"] = self.request.GET.get("status", "")
        ctx["sees_all"] = self._sees_all()
        ctx["can_open"] = self.request.user.has_capability(Capability.MANAGE_CASH_DRAWER)
        ctx["current_shift"] = CashDrawerShift.open_for(self.request.user)
        return ctx


class OpenShiftView(CapabilityRequiredMixin, View):
    required_capability = Capability.MANAGE_CASH_DRAWER
    template_name = "sales/shift_open.html"

    def get(self, request):
        existing = CashDrawerShift.open_for(request.user)
        if existing is not None:
            messages.info(request, _("You already have an open till session."))
            return redirect("sales:shift_detail", pk=existing.pk)
        return render(request, self.template_name, {"form": OpenShiftForm()})

    def post(self, request):
        form = OpenShiftForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form})
        try:
            shift = open_shift(
                cashier=request.user,
                register_name=form.cleaned_data.get("register_name", ""),
                opening_float=form.cleaned_data["opening_float"],
                note=form.cleaned_data.get("note", ""),
            )
        except (SaleError, ValidationError) as exc:
            messages.error(request, "; ".join(exc.messages))
            return redirect("sales:shift_list")
        log_action(
            AuditLog.Action.SHIFT_OPEN,
            request=request,
            target=f"shift:{shift.number}",
            detail=_("Opening float %(float)s on %(register)s.")
            % {"float": shift.opening_float, "register": shift.register_name},
        )
        messages.success(
            request, _("Till session %(n)s opened.") % {"n": shift.number}
        )
        return redirect("sales:shift_detail", pk=shift.pk)


class ShiftDetailView(CapabilityRequiredMixin, DetailView):
    """The till session's Z report and management controls."""

    required_capabilities = (
        Capability.MANAGE_CASH_DRAWER,
        Capability.VIEW_CASH_REPORTS,
    )
    require_all = False
    model = CashDrawerShift
    template_name = "sales/shift_detail.html"
    context_object_name = "shift"

    def get_queryset(self):
        qs = CashDrawerShift.objects.select_related("cashier", "closed_by")
        # Without oversight, a cashier can only open their own drawers' reports.
        if not self.request.user.has_capability(Capability.VIEW_CASH_REPORTS):
            qs = qs.filter(cashier=self.request.user)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        shift = self.object
        ctx["summary"] = compute_shift_summary(shift)
        ctx["movements"] = shift.movements.select_related("created_by")
        ctx["sales"] = shift.sales.select_related("customer").order_by("-created_at")
        can_manage = (
            shift.is_open
            and self.request.user.has_capability(Capability.MANAGE_CASH_DRAWER)
            and _can_manage_shift(self.request.user, shift)
        )
        ctx["can_manage"] = can_manage
        if can_manage:
            ctx["close_form"] = CloseShiftForm()
            ctx["movement_form"] = CashMovementForm()
        return ctx


class CloseShiftView(CapabilityRequiredMixin, View):
    required_capability = Capability.MANAGE_CASH_DRAWER

    def post(self, request, pk):
        shift = get_object_or_404(CashDrawerShift, pk=pk)
        if not _can_manage_shift(request.user, shift):
            raise PermissionDenied("You cannot close this till session.")
        form = CloseShiftForm(request.POST)
        if not form.is_valid():
            messages.error(request, _("Enter the counted cash amount to close."))
            return redirect("sales:shift_detail", pk=pk)
        try:
            shift = close_shift(
                shift,
                counted_amount=form.cleaned_data["counted_amount"],
                user=request.user,
                note=form.cleaned_data.get("note", ""),
            )
        except (SaleError, ValidationError) as exc:
            messages.error(request, "; ".join(exc.messages))
            return redirect("sales:shift_detail", pk=pk)
        log_action(
            AuditLog.Action.SHIFT_CLOSE,
            request=request,
            target=f"shift:{shift.number}",
            detail=_("Counted %(counted)s, expected %(expected)s, over/short %(diff)s.")
            % {
                "counted": shift.counted_amount,
                "expected": shift.expected_cash,
                "diff": shift.over_short,
            },
        )
        messages.success(
            request, _("Till session %(n)s closed.") % {"n": shift.number}
        )
        return redirect("sales:shift_detail", pk=pk)


class CashMovementView(CapabilityRequiredMixin, View):
    required_capability = Capability.MANAGE_CASH_DRAWER

    def post(self, request, pk):
        shift = get_object_or_404(CashDrawerShift, pk=pk)
        if not _can_manage_shift(request.user, shift):
            raise PermissionDenied("You cannot record cash on this till session.")
        form = CashMovementForm(request.POST)
        if not form.is_valid():
            messages.error(request, _("Please enter a valid cash movement."))
            return redirect("sales:shift_detail", pk=pk)
        try:
            movement = record_cash_movement(
                shift,
                movement_type=form.cleaned_data["movement_type"],
                amount=form.cleaned_data["amount"],
                reason=form.cleaned_data["reason"],
                user=request.user,
            )
        except (SaleError, ValidationError) as exc:
            messages.error(request, "; ".join(exc.messages))
            return redirect("sales:shift_detail", pk=pk)
        log_action(
            AuditLog.Action.CASH_MOVEMENT,
            request=request,
            target=f"shift:{shift.number}",
            detail=_("%(type)s %(amount)s: %(reason)s")
            % {
                "type": movement.get_movement_type_display(),
                "amount": movement.amount,
                "reason": movement.reason,
            },
        )
        messages.success(request, _("Cash movement recorded."))
        return redirect("sales:shift_detail", pk=pk)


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

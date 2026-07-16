from decimal import Decimal

from django import forms
from django.utils.translation import gettext_lazy as _

from apps.accounts.forms import StyledFormMixin

from .models import CashMovement, Customer, Sale

# Payment methods a cashier can pick for the money part of a sale. Store-card
# points aren't chosen here — they're redeemed through their own input and
# recorded automatically — so they're filtered out of the dropdowns.
MONEY_PAYMENT_METHODS = [
    (value, label)
    for value, label in Sale.PaymentMethod.choices
    if value != Sale.PaymentMethod.POINTS
]


class CustomerForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Customer
        fields = ["name", "email", "phone", "address", "tax_id", "notes", "is_active"]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 2}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }
        labels = {
            "name": _("Name"),
            "email": _("Email"),
            "phone": _("Phone"),
            "address": _("Address"),
            "tax_id": _("Tax ID"),
            "notes": _("Notes"),
            "is_active": _("Active"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_widgets()


class CheckoutForm(StyledFormMixin, forms.Form):
    """Payment details submitted alongside the POS cart."""

    # A classic dropdown (not a type-to-search box) so cashiers can pick a
    # customer with a single click, and "Walk-in customer" is visible as the
    # default. The customer base for a single store stays comfortably small.
    customer = forms.ModelChoiceField(
        queryset=Customer.objects.filter(is_active=True),
        required=False,
        empty_label=_("Walk-in customer"),
        label=_("Customer"),
    )
    payment_method = forms.ChoiceField(
        choices=MONEY_PAYMENT_METHODS, label=_("Payment method")
    )
    # The discount is entered as a percentage: the cashier types "10" and the
    # POS subtracts 10% of the price. This is the only discount input the
    # cashier sees; the amount it works out to is derived by the POS JavaScript
    # and carried in the hidden ``discount_total`` field below, which stays the
    # single authoritative figure the sale is built from.
    discount_percent = forms.DecimalField(
        min_value=Decimal("0"), max_value=Decimal("100"),
        max_digits=5, decimal_places=2,
        required=False, initial=Decimal("0.00"), label=_("Discount %"),
        widget=forms.NumberInput(attrs={
            "step": "0.01", "min": "0", "max": "100",
            "inputmode": "decimal", "placeholder": "0",
        }),
        help_text=_("Percentage off the price. The amount is subtracted automatically."),
    )
    # Derived from the percentage by the POS JavaScript and submitted as a
    # hidden field — the cashier never edits it directly.
    discount_total = forms.DecimalField(
        min_value=Decimal("0"), max_digits=14, decimal_places=2,
        required=False, initial=Decimal("0.00"), label=_("Discount amount"),
        widget=forms.HiddenInput(),
    )
    amount_tendered = forms.DecimalField(
        min_value=Decimal("0"), max_digits=14, decimal_places=2,
        required=False, initial=Decimal("0.00"), label=_("Amount tendered"),
        help_text=_("Filled in automatically with the amount due. "
                    "Change it only if the customer hands over a different amount."),
    )
    # Store-card points to spend on this sale. Only usable when a customer with a
    # card is selected; the POS caps it at the customer's balance and the sale
    # total, and the server re-checks the balance before charging the card.
    points_redeemed = forms.IntegerField(
        min_value=0, required=False, initial=0, label=_("Points to use"),
        widget=forms.NumberInput(attrs={
            "min": "0", "step": "1", "inputmode": "numeric", "placeholder": "0",
        }),
        help_text=_("Store-card points to redeem — 1 point pays 1 денар. "
                    "Leave at 0 to keep them for later."),
    )
    due_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
        label=_("Payment due (credit sales)"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_widgets()

    def clean_discount_total(self):
        return self.cleaned_data.get("discount_total") or Decimal("0.00")

    def clean_amount_tendered(self):
        return self.cleaned_data.get("amount_tendered") or Decimal("0.00")

    def clean_points_redeemed(self):
        return self.cleaned_data.get("points_redeemed") or 0

    def clean(self):
        cleaned = super().clean()
        # Points can only be spent against a selected customer's own card.
        if cleaned.get("points_redeemed") and not cleaned.get("customer"):
            self.add_error(
                "points_redeemed",
                _("Select a customer with a store card to redeem points."),
            )
        return cleaned


class VoidSaleForm(StyledFormMixin, forms.Form):
    reason = forms.CharField(
        max_length=255,
        label=_("Reason"),
        widget=forms.TextInput(attrs={"placeholder": _("Reason for voiding this sale")}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_widgets()


class ReturnSaleForm(StyledFormMixin, forms.Form):
    """Select line items and quantities to return, and how to refund them.

    The per-item quantity inputs are built from the sale's own lines, so the
    form only ever offers what is actually still returnable (sold − already
    returned). The service re-checks every quantity under a row lock, so this
    is a UX guard, not the authority.
    """

    refund_method = forms.ChoiceField(
        choices=Sale.PaymentMethod.choices, label=_("Refund method"),
    )
    reason = forms.CharField(
        max_length=255, label=_("Reason"),
        widget=forms.TextInput(attrs={"placeholder": _("Reason for this return")}),
    )

    def __init__(self, *args, sale=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.sale = sale
        self._returnable = []
        if sale is not None:
            for item in sale.items.select_related("product"):
                remaining = item.returnable_quantity
                if remaining <= 0:
                    continue
                name = f"qty_{item.pk}"
                self.fields[name] = forms.DecimalField(
                    required=False,
                    min_value=Decimal("0"),
                    max_value=remaining,
                    max_digits=12,
                    decimal_places=3,
                    initial=Decimal("0"),
                    label=item.display_name,
                    widget=forms.NumberInput(attrs={
                        "step": "any", "min": "0", "max": str(remaining),
                        "inputmode": "decimal", "placeholder": "0",
                    }),
                )
                self._returnable.append((item, name, remaining))
        self._style_widgets()

    def returnable_rows(self):
        """Yield ``(sale_item, bound_qty_field, remaining)`` for each open line."""
        for item, name, remaining in self._returnable:
            yield item, self[name], remaining

    @property
    def has_returnable_items(self) -> bool:
        return bool(self._returnable)

    def clean(self):
        cleaned = super().clean()
        lines = []
        for item, name, _remaining in self._returnable:
            qty = cleaned.get(name) or Decimal("0")
            if qty > 0:
                lines.append({"sale_item_id": item.pk, "quantity": qty})
        if not lines:
            raise forms.ValidationError(
                _("Enter a quantity for at least one item to return.")
            )
        # Consumed by the view to drive create_return().
        self.return_lines = lines
        return cleaned


class PaymentForm(StyledFormMixin, forms.Form):
    amount = forms.DecimalField(
        min_value=Decimal("0.01"), max_digits=14, decimal_places=2, label=_("Amount")
    )
    method = forms.ChoiceField(choices=MONEY_PAYMENT_METHODS, label=_("Method"))
    reference = forms.CharField(max_length=100, required=False, label=_("Reference"))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_widgets()


class OpenShiftForm(StyledFormMixin, forms.Form):
    """Open a till session with a starting cash float."""

    register_name = forms.CharField(
        max_length=50, required=False, initial="Main register",
        label=_("Register"),
        help_text=_("Which till this session is for."),
    )
    opening_float = forms.DecimalField(
        min_value=Decimal("0"), max_digits=14, decimal_places=2,
        initial=Decimal("0.00"), label=_("Opening float"),
        widget=forms.NumberInput(attrs={"step": "0.01", "min": "0",
                                        "inputmode": "decimal"}),
        help_text=_("Cash placed in the drawer to make change."),
    )
    note = forms.CharField(
        max_length=255, required=False, label=_("Note"),
        widget=forms.TextInput(attrs={"placeholder": _("Optional")}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_widgets()

    def clean_opening_float(self):
        return self.cleaned_data.get("opening_float") or Decimal("0.00")


class CloseShiftForm(StyledFormMixin, forms.Form):
    """Close a till session with the physically counted cash."""

    counted_amount = forms.DecimalField(
        min_value=Decimal("0"), max_digits=14, decimal_places=2,
        label=_("Counted cash"),
        widget=forms.NumberInput(attrs={"step": "0.01", "min": "0",
                                        "inputmode": "decimal"}),
        help_text=_("The total cash you counted in the drawer."),
    )
    note = forms.CharField(
        max_length=255, required=False, label=_("Note"),
        widget=forms.TextInput(attrs={"placeholder": _("Reason for any difference, etc.")}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_widgets()


class CashMovementForm(StyledFormMixin, forms.Form):
    """Record a manual cash paid-in / paid-out on an open drawer."""

    movement_type = forms.ChoiceField(
        choices=CashMovement.Type.choices, label=_("Type"),
    )
    amount = forms.DecimalField(
        min_value=Decimal("0.01"), max_digits=14, decimal_places=2,
        label=_("Amount"),
        widget=forms.NumberInput(attrs={"step": "0.01", "min": "0",
                                        "inputmode": "decimal"}),
    )
    reason = forms.CharField(
        max_length=255, label=_("Reason"),
        widget=forms.TextInput(attrs={"placeholder": _("e.g. float top-up, supplier paid")}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_widgets()

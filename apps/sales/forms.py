from decimal import Decimal

from django import forms
from django.utils.translation import gettext_lazy as _

from apps.accounts.forms import StyledFormMixin

from .models import Customer, Sale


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
        choices=Sale.PaymentMethod.choices, label=_("Payment method")
    )
    # The discount is entered as a percentage: the cashier types "10" and the
    # POS subtracts 10% of the price. This is the only discount input the
    # cashier sees; the amount it works out to is derived by the POS JavaScript
    # and carried in the hidden ``discount_total`` field below, which stays the
    # single authoritative figure the sale is built from.
    # Rendered empty (with a "0" placeholder), never pre-filled with "0.00":
    # a pre-filled zero means the cashier typing "10" ends up with "0.0010"
    # instead of "10", which reads as ~0% off and looks like nothing happened.
    discount_percent = forms.DecimalField(
        min_value=Decimal("0"), max_value=Decimal("100"),
        max_digits=5, decimal_places=2,
        required=False, label=_("Discount %"),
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


class VoidSaleForm(StyledFormMixin, forms.Form):
    reason = forms.CharField(
        max_length=255,
        label=_("Reason"),
        widget=forms.TextInput(attrs={"placeholder": _("Reason for voiding this sale")}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_widgets()


class PaymentForm(StyledFormMixin, forms.Form):
    amount = forms.DecimalField(
        min_value=Decimal("0.01"), max_digits=14, decimal_places=2, label=_("Amount")
    )
    method = forms.ChoiceField(choices=Sale.PaymentMethod.choices, label=_("Method"))
    reference = forms.CharField(max_length=100, required=False, label=_("Reference"))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_widgets()

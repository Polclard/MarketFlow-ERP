from decimal import Decimal

from django import forms
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

from apps.accounts.forms import StyledFormMixin
from apps.accounts.widgets import AutocompleteSelect, limit_choices_to_selected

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

    customer = forms.ModelChoiceField(
        queryset=Customer.objects.filter(is_active=True),
        required=False,
        empty_label=_("Walk-in customer"),
        label=_("Customer"),
        widget=AutocompleteSelect(placeholder=_("Search customer by name, email or phone…")),
    )
    payment_method = forms.ChoiceField(
        choices=Sale.PaymentMethod.choices, label=_("Payment method")
    )
    discount_total = forms.DecimalField(
        min_value=Decimal("0"), max_digits=14, decimal_places=2,
        required=False, initial=Decimal("0.00"), label=_("Discount"),
    )
    amount_tendered = forms.DecimalField(
        min_value=Decimal("0"), max_digits=14, decimal_places=2,
        required=False, initial=Decimal("0.00"), label=_("Amount tendered"),
    )
    due_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
        label=_("Payment due (credit sales)"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["customer"].widget.search_url = reverse_lazy("sales:customer_search")
        # Render only the selected customer (if any); the rest are searched on
        # demand, so the POS page stays small with thousands of customers.
        limit_choices_to_selected(self["customer"])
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

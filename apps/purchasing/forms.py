from django import forms
from django.forms import inlineformset_factory
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

from apps.accounts.forms import StyledFormMixin
from apps.accounts.widgets import ProductAutocompleteSelect, limit_choices_to_selected
from apps.inventory.models import Product

from .models import PurchaseOrder, PurchaseOrderItem, Supplier


class LocalizedProductChoiceField(forms.ModelChoiceField):
    """Product dropdown that labels options in the active language.

    Uses ``Product.display_name`` (which falls back to the English name when no
    translation exists) so a worker who reads Macedonian sees Macedonian product
    names in the option list instead of the English ``__str__`` output.
    """

    def label_from_instance(self, obj):
        return f"{obj.display_name} ({obj.sku})"


class SupplierForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Supplier
        fields = [
            "name", "contact_person", "email", "phone",
            "address", "tax_id", "notes", "is_active",
        ]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 2}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }
        labels = {
            "name": _("Name"),
            "contact_person": _("Contact person"),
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


class PurchaseOrderForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = PurchaseOrder
        fields = ["supplier", "order_date", "expected_date", "notes"]
        widgets = {
            "order_date": forms.DateInput(attrs={"type": "date"}),
            "expected_date": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }
        labels = {
            "supplier": _("Supplier"),
            "order_date": _("Order date"),
            "expected_date": _("Expected date"),
            "notes": _("Notes"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["supplier"].queryset = Supplier.objects.filter(is_active=True)
        self._style_widgets()


class PurchaseOrderItemForm(StyledFormMixin, forms.ModelForm):
    product = LocalizedProductChoiceField(
        queryset=Product.objects.none(),
        widget=ProductAutocompleteSelect(placeholder=_("Search product by name, SKU or barcode…")),
    )

    class Meta:
        model = PurchaseOrderItem
        fields = ["product", "quantity", "unit_cost"]
        labels = {
            "product": _("Product"),
            "quantity": _("Quantity"),
            "unit_cost": _("Unit cost"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["product"]
        # Validate against the full active catalogue …
        field.queryset = Product.objects.filter(is_active=True)
        field.label = _("Product")
        field.widget.search_url = reverse_lazy("purchasing:product_search")
        # … but only render the currently-selected product, so the page does
        # not grow an <option> per product when the catalogue is large.
        selected = limit_choices_to_selected(self["product"])
        if selected is not None and getattr(selected, "image", None):
            field.widget.images = {str(selected.pk): selected.image.url}
        self._style_widgets()


PurchaseOrderItemFormSet = inlineformset_factory(
    PurchaseOrder,
    PurchaseOrderItem,
    form=PurchaseOrderItemForm,
    extra=3,
    can_delete=True,
    min_num=1,
    validate_min=True,
)

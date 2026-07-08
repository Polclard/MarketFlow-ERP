from django import forms
from django.forms import inlineformset_factory
from django.utils.translation import gettext_lazy as _

from apps.accounts.forms import StyledFormMixin
from apps.inventory.models import Product

from .models import PurchaseOrder, PurchaseOrderItem, Supplier


class ProductImageSelect(forms.Select):
    """Product ``<select>`` that tags each option with its image URL.

    A ``data-image`` attribute is added to every option that has an uploaded
    picture, so the order form can show a thumbnail next to the dropdown as
    soon as a product is chosen — no extra request needed.
    """

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(
            name, value, label, selected, index, subindex, attrs
        )
        instance = getattr(value, "instance", None)
        if instance is not None and getattr(instance, "image", None):
            option["attrs"]["data-image"] = instance.image.url
        return option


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
        queryset=Product.objects.none(), widget=ProductImageSelect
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
        self.fields["product"].queryset = Product.objects.filter(is_active=True)
        self.fields["product"].label = _("Product")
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

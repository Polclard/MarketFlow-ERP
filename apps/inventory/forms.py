from decimal import Decimal

from django import forms
from django.utils.translation import gettext_lazy as _

from apps.accounts.forms import StyledFormMixin

from .models import Category, Product


class CategoryForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "name_mk", "description", "description_mk", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_widgets()


class ProductForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            "name",
            "name_mk",
            "sku",
            "barcode",
            "category",
            "description",
            "description_mk",
            "unit",
            "cost_price",
            "sale_price",
            "tax_rate",
            "reorder_level",
            "image",
            "is_active",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }
        # Fields whose model verbose_name is not a translatable string get an
        # explicit translated label / help text here so the form reads fully in
        # the active language.
        labels = {
            "sku": _("SKU"),
            "barcode": _("Barcode"),
            "category": _("Category"),
            "cost_price": _("Cost price"),
            "sale_price": _("Sale price"),
            "tax_rate": _("Tax rate"),
            "reorder_level": _("Reorder level"),
            "image": _("Image"),
            "is_active": _("Active"),
        }
        help_texts = {
            "barcode": _("Scannable barcode (EAN/UPC). Optional but must be unique."),
            "cost_price": _("What the store pays per unit."),
            "sale_price": _("Retail price per unit (before tax)."),
            "tax_rate": _("Sales tax percentage applied at checkout (e.g. 8.50)."),
            "reorder_level": _("Trigger a low-stock alert at or below this quantity."),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Only allow assigning to active categories.
        self.fields["category"].queryset = Category.objects.filter(is_active=True)
        self._style_widgets()

    def clean_barcode(self):
        # Normalise blank barcodes to NULL so the unique constraint ignores them.
        barcode = (self.cleaned_data.get("barcode") or "").strip()
        return barcode or None

    def clean_sku(self):
        return self.cleaned_data["sku"].strip()

    def clean(self):
        cleaned = super().clean()
        cost = cleaned.get("cost_price")
        price = cleaned.get("sale_price")
        if cost is not None and price is not None and price < cost:
            self.add_error(
                "sale_price",
                _("Sale price is below cost price — this product would sell at a loss."),
            )
        return cleaned


class StockAdjustmentForm(StyledFormMixin, forms.Form):
    """Manually set a product's on-hand quantity (stock take / correction)."""

    counted_quantity = forms.DecimalField(
        min_value=Decimal("0"),
        max_digits=12,
        decimal_places=3,
        label=_("Counted quantity on hand"),
    )
    reason = forms.CharField(
        max_length=255,
        required=True,
        label=_("Reason"),
        widget=forms.TextInput(attrs={"placeholder": _("e.g. stock take, damage, spoilage")}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_widgets()

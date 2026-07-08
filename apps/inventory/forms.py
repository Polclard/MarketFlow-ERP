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
                "Sale price is below cost price — this product would sell at a loss.",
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
        widget=forms.TextInput(attrs={"placeholder": _("e.g. stock take, damage, spoilage")}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_widgets()

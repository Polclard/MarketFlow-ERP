from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)[:120]
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("inventory:category_list")


class ProductQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)

    def low_stock(self):
        """Active products at or below their reorder level."""
        return self.filter(
            is_active=True,
            quantity_in_stock__lte=models.F("reorder_level"),
        )


class Product(models.Model):
    class Unit(models.TextChoices):
        EACH = "each", "Each"
        KILOGRAM = "kg", "Kilogram"
        GRAM = "g", "Gram"
        LITER = "l", "Liter"
        MILLILITER = "ml", "Milliliter"
        PACK = "pack", "Pack"

    name = models.CharField(max_length=200)
    sku = models.CharField(
        "SKU",
        max_length=50,
        unique=True,
        help_text="Internal stock-keeping unit. Must be unique.",
    )
    barcode = models.CharField(
        max_length=64,
        blank=True,
        null=True,
        unique=True,
        help_text="Scannable barcode (EAN/UPC). Optional but must be unique.",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
    )
    description = models.TextField(blank=True)
    unit = models.CharField(max_length=8, choices=Unit.choices, default=Unit.EACH)

    cost_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="What the store pays per unit.",
    )
    sale_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Retail price per unit (before tax).",
    )
    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Sales tax percentage applied at checkout (e.g. 8.50).",
    )

    quantity_in_stock = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        help_text="Current stock on hand. Maintained via stock movements.",
    )
    reorder_level = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
        help_text="Trigger a low-stock alert at or below this quantity.",
    )

    image = models.ImageField(upload_to="products/", blank=True, null=True)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="products_created",
    )

    objects = ProductQuerySet.as_manager()

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["name"]),
            models.Index(fields=["is_active"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.sku})"

    def get_absolute_url(self):
        return reverse("inventory:product_detail", args=[self.pk])

    # -- Derived helpers ---------------------------------------------------
    @property
    def is_low_stock(self) -> bool:
        return self.is_active and self.quantity_in_stock <= self.reorder_level

    @property
    def is_out_of_stock(self) -> bool:
        return self.quantity_in_stock <= 0

    @property
    def margin(self) -> Decimal:
        """Absolute profit per unit at current prices."""
        return (self.sale_price or Decimal("0")) - (self.cost_price or Decimal("0"))

    @property
    def stock_value(self) -> Decimal:
        """Value of current stock at cost."""
        return (self.cost_price or Decimal("0")) * (self.quantity_in_stock or Decimal("0"))


class StockMovement(models.Model):
    """
    Append-only ledger of every change to a product's stock level.

    Combined with the denormalized ``Product.quantity_in_stock`` (updated in the
    same DB transaction), this gives both fast reads and a full audit trail of
    how stock reached its current value.
    """

    class Type(models.TextChoices):
        IN = "in", "Stock in"
        OUT = "out", "Stock out"
        ADJUSTMENT = "adjust", "Adjustment"

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="movements",
    )
    movement_type = models.CharField(max_length=8, choices=Type.choices)
    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        help_text="Signed change to stock (positive = increase, negative = decrease).",
    )
    stock_after = models.DecimalField(max_digits=12, decimal_places=3)
    reason = models.CharField(max_length=255, blank=True)
    reference = models.CharField(
        max_length=64,
        blank=True,
        help_text="Related document, e.g. a purchase order or sale number.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="stock_movements",
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["product", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.get_movement_type_display()} {self.quantity} of {self.product.sku}"

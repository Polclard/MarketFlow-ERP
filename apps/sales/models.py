import secrets
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


def generate_card_number() -> str:
    """Return a fresh, unique store-card number.

    A 13-digit barcode-friendly number in the in-store EAN range (prefix "2"),
    so a card can be printed and scanned at the till. Used as the field default
    so a customer is numbered the moment they're created — including through
    ``bulk_create``, which never calls ``save``.
    """
    while True:
        candidate = "2" + "".join(secrets.choice("0123456789") for _ in range(12))
        # Only brand-new customers reach here (rows loaded from the database
        # already carry a number), so this guard query stays cheap.
        if not Customer.objects.filter(card_number=candidate).exists():
            return candidate


class Customer(models.Model):
    name = models.CharField(max_length=200)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=32, blank=True)
    address = models.TextField(blank=True)
    tax_id = models.CharField("Tax ID", max_length=50, blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    # Store loyalty card. Every registered customer is issued a card number
    # automatically; it identifies them at the till and carries their points.
    card_number = models.CharField(
        max_length=32,
        unique=True,
        default=generate_card_number,
        editable=False,
        help_text="Auto-issued store-card number.",
    )
    # Loyalty points balance. One point is worth one unit of currency (1 point =
    # 1 ден) when redeemed at the POS. Points are whole numbers — the denar has
    # no sub-unit — so the balance is a plain integer.
    loyalty_points = models.PositiveIntegerField(
        default=0,
        help_text="Store-card points. 1 point = 1 денар of value.",
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("sales:customer_detail", args=[self.pk])


class Sale(models.Model):
    class Status(models.TextChoices):
        COMPLETED = "completed", _("Completed")
        VOIDED = "voided", _("Voided")

    class PaymentMethod(models.TextChoices):
        CASH = "cash", _("Cash")
        CARD = "card", _("Card")
        MOBILE = "mobile", _("Mobile / wallet")
        CREDIT = "credit", _("Store credit (pay later)")
        POINTS = "points", _("Store card points")

    number = models.CharField(max_length=20, unique=True, editable=False, blank=True)
    customer = models.ForeignKey(
        Customer,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sales",
        help_text="Leave blank for a walk-in customer.",
    )
    cashier = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sales_made",
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.COMPLETED
    )
    payment_method = models.CharField(
        max_length=10, choices=PaymentMethod.choices, default=PaymentMethod.CASH
    )

    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    tax_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    discount_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    amount_tendered = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    change_due = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))

    # Loyalty points settled against this sale. ``points_redeemed`` are points
    # the customer spent (1 point = 1 денар off the amount due); ``points_earned``
    # are points awarded on the money actually paid. Both are whole numbers.
    points_redeemed = models.PositiveIntegerField(default=0)
    points_earned = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(default=timezone.now, editable=False, db_index=True)

    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sales_voided",
    )
    void_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["-created_at"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self):
        return self.number or f"Sale #{self.pk}"

    def get_absolute_url(self):
        return reverse("sales:sale_detail", args=[self.pk])

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.number:
            self.number = f"S-{self.pk:06d}"
            super().save(update_fields=["number"])

    @property
    def is_voided(self) -> bool:
        return self.status == self.Status.VOIDED

    @property
    def total_items(self):
        return self.items.count()


class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        "inventory.Product",
        on_delete=models.PROTECT,
        related_name="sale_items",
    )
    # Snapshots so historical receipts stay accurate even if the product changes.
    product_name = models.CharField(max_length=200)
    sku = models.CharField(max_length=50, blank=True)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    line_subtotal = models.DecimalField(max_digits=14, decimal_places=2)
    line_tax = models.DecimalField(max_digits=14, decimal_places=2)
    line_total = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.quantity} × {self.product_name}"

    @property
    def display_name(self):
        """Localized product name for display.

        Prefers the live product's name in the active language (so a store
        running in Macedonian sees Macedonian names on receipts and reports),
        and falls back to the English snapshot captured at sale time.
        """
        if self.product_id:
            name = self.product.display_name
            if name:
                return name
        return self.product_name


class Invoice(models.Model):
    class Status(models.TextChoices):
        PAID = "paid", _("Paid")
        UNPAID = "unpaid", _("Unpaid")
        PARTIAL = "partial", _("Partially paid")

    number = models.CharField(max_length=20, unique=True, editable=False, blank=True)
    sale = models.OneToOneField(
        Sale, on_delete=models.CASCADE, related_name="invoice"
    )
    status = models.CharField(
        max_length=8, choices=Status.choices, default=Status.PAID
    )
    issued_at = models.DateTimeField(default=timezone.now)
    due_date = models.DateField(null=True, blank=True)

    amount_paid = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))

    # Billing snapshot (independent of the customer record).
    billing_name = models.CharField(max_length=200, blank=True)
    billing_address = models.TextField(blank=True)

    class Meta:
        ordering = ["-issued_at"]

    def __str__(self):
        return self.number or f"Invoice for {self.sale}"

    def get_absolute_url(self):
        return reverse("sales:invoice_detail", args=[self.pk])

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.number:
            self.number = f"INV-{self.pk:06d}"
            super().save(update_fields=["number"])

    @property
    def total(self) -> Decimal:
        return self.sale.total

    @property
    def balance_due(self) -> Decimal:
        return max(self.sale.total - self.amount_paid, Decimal("0.00"))

    def recompute_status(self):
        total = self.sale.total
        if self.amount_paid <= 0:
            self.status = self.Status.UNPAID
        elif self.amount_paid >= total:
            self.status = self.Status.PAID
        else:
            self.status = self.Status.PARTIAL


class Payment(models.Model):
    """A payment recorded against an invoice (supports credit sales)."""

    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name="payments"
    )
    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    method = models.CharField(
        max_length=10, choices=Sale.PaymentMethod.choices, default=Sale.PaymentMethod.CASH
    )
    reference = models.CharField(max_length=100, blank=True)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="payments_received",
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.amount} on {self.invoice.number}"

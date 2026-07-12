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


class CashDrawerShift(models.Model):
    """A till session — the accountability unit for a cash drawer.

    A cashier opens a shift with a starting *float* (the cash placed in the
    drawer to make change), rings sales through it, records any manual cash
    paid in or out, and finally closes it with a physically **counted** amount.
    The counted amount is reconciled against the *expected* cash the system
    computed (opening float + cash taken on sales − change given ± paid-in/out),
    yielding an over/short figure. Closing produces the end-of-day **Z report**
    for that cashier/register.

    Like sales, a shift is a financial record: it is closed, never deleted, and
    its closing figures are snapshotted so the Z report stays reproducible.
    """

    class Status(models.TextChoices):
        OPEN = "open", _("Open")
        CLOSED = "closed", _("Closed")

    number = models.CharField(max_length=20, unique=True, editable=False, blank=True)
    # A plain label identifying the physical till, so a Z report reads "per
    # register" without the weight of a full register directory a single store
    # does not need.
    register_name = models.CharField(
        max_length=50,
        default="Main register",
        help_text="Which till / register this session belongs to.",
    )
    cashier = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="cash_shifts",
        help_text="The employee operating this drawer.",
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.OPEN
    )

    opening_float = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal("0.00"),
        help_text="Cash placed in the drawer at open, to make change.",
    )
    opened_at = models.DateTimeField(default=timezone.now, editable=False, db_index=True)
    opening_note = models.CharField(max_length=255, blank=True)

    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="cash_shifts_closed",
    )
    closing_note = models.CharField(max_length=255, blank=True)

    # Snapshotted at close so the Z report's reconciliation never drifts, even
    # if a sale is voided afterwards. Null while the shift is still open.
    counted_amount = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        help_text="Cash physically counted in the drawer at close.",
    )
    expected_cash = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        help_text="Cash the system expected in the drawer at close.",
    )
    over_short = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        help_text="Counted − expected. Positive is over, negative is short.",
    )

    class Meta:
        ordering = ["-opened_at"]
        constraints = [
            # A cashier can only have one drawer open at a time; the partial
            # unique index is a database-level backstop for the service check.
            models.UniqueConstraint(
                fields=["cashier"],
                condition=models.Q(status="open"),
                name="one_open_shift_per_cashier",
            )
        ]

    def __str__(self):
        return self.number or f"Shift #{self.pk}"

    def get_absolute_url(self):
        return reverse("sales:shift_detail", args=[self.pk])

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.number:
            # A "Z" prefix — the classic name for an end-of-day till report.
            self.number = f"Z-{self.pk:06d}"
            super().save(update_fields=["number"])

    @property
    def is_open(self) -> bool:
        return self.status == self.Status.OPEN

    @classmethod
    def open_for(cls, user):
        """Return the user's currently-open shift, or ``None``."""
        if not getattr(user, "pk", None):
            return None
        return cls.objects.filter(cashier=user, status=cls.Status.OPEN).first()


class CashMovement(models.Model):
    """A manual cash-in or cash-out on an open drawer (a "paid-in"/"paid-out").

    Covers cash that enters or leaves the drawer outside of a sale — a float
    top-up, a supplier paid in cash, petty-cash withdrawals — so the expected
    cash at close reflects reality.
    """

    class Type(models.TextChoices):
        IN = "in", _("Paid in")
        OUT = "out", _("Paid out")

    shift = models.ForeignKey(
        CashDrawerShift, on_delete=models.CASCADE, related_name="movements"
    )
    movement_type = models.CharField(max_length=3, choices=Type.choices)
    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    reason = models.CharField(max_length=255)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="cash_movements",
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.get_movement_type_display()} {self.amount}"

    @property
    def signed_amount(self) -> Decimal:
        """The amount with its drawer sign: paid-in adds, paid-out subtracts."""
        if self.movement_type == self.Type.OUT:
            return -self.amount
        return self.amount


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
    # The till session this sale was rung up on, when one was open. Nullable so
    # a sale never depends on a shift being open (existing flows keep working);
    # it is what lets a shift reconcile the cash its sales brought in.
    shift = models.ForeignKey(
        "sales.CashDrawerShift",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sales",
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

from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .managers import UserManager
from .permissions import Role, capabilities_for


class User(AbstractUser):
    """
    Custom user model for MarketFlow employees.

    Using a custom model from day one (a Django best practice) lets us attach a
    ``role`` that drives capability-based authorization without abusing the
    ``is_superuser`` flag for everyday staff.
    """

    # Override to make email meaningful and unique for account recovery.
    email = models.EmailField("email address", unique=True)

    role = models.CharField(
        _("role"),
        max_length=20,
        choices=Role.CHOICES,
        default=Role.CASHIER,
        help_text=_("Determines which parts of the system this employee can access."),
    )
    phone = models.CharField(
        max_length=32,
        blank=True,
        validators=[
            RegexValidator(
                r"^[0-9+()\-\s]{6,32}$",
                _("Enter a valid phone number."),
            )
        ],
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Deactivate instead of deleting to preserve sales history.",
    )

    objects = UserManager()

    class Meta:
        ordering = ["username"]
        permissions = [
            ("access_pos", "Can operate the point of sale"),
        ]

    def __str__(self):
        full = self.get_full_name()
        return f"{full} ({self.username})" if full else self.username

    # -- Capability-based authorization ------------------------------------
    @property
    def capabilities(self) -> set[str]:
        """Effective capabilities for this account.

        A Django superuser implicitly holds every capability; everyone else is
        limited to what their role grants.
        """
        if self.is_superuser:
            from .permissions import _ALL

            return set(_ALL)
        return capabilities_for(self.role)

    def has_capability(self, capability: str) -> bool:
        """Return True if this active user may exercise ``capability``."""
        if not self.is_active:
            return False
        return capability in self.capabilities

    @property
    def role_label(self) -> str:
        return self.get_role_display()


class AuditLog(models.Model):
    """
    Immutable-by-convention audit trail of security- and business-sensitive
    actions (logins, user changes, stock adjustments, sales, voids, ...).

    Records are only ever created, never edited, giving the store owner a
    tamper-evident history of who did what.
    """

    class Action(models.TextChoices):
        LOGIN = "login", _("Login")
        LOGIN_FAILED = "login_failed", _("Failed login")
        LOGOUT = "logout", _("Logout")
        LOCKOUT = "lockout", _("Account lockout")
        CREATE = "create", _("Create")
        UPDATE = "update", _("Update")
        DELETE = "delete", _("Delete")
        STOCK_ADJUST = "stock_adjust", _("Stock adjustment")
        SALE = "sale", _("Sale completed")
        SALE_VOID = "sale_void", _("Sale voided")
        SALE_RETURN = "sale_return", _("Sale returned / refunded")
        PAYMENT = "payment", _("Payment recorded")
        PO_RECEIVE = "po_receive", _("Purchase order received")
        SHIFT_OPEN = "shift_open", _("Till session opened")
        SHIFT_CLOSE = "shift_close", _("Till session closed")
        CASH_MOVEMENT = "cash_movement", _("Cash paid in/out")

    actor = models.ForeignKey(
        "accounts.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_entries",
    )
    actor_label = models.CharField(
        max_length=150,
        blank=True,
        help_text="Snapshot of the actor's name, retained even if the user is removed.",
    )
    action = models.CharField(max_length=32, choices=Action.choices)
    target = models.CharField(
        max_length=255,
        blank=True,
        help_text="Human-readable description of what was affected.",
    )
    detail = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "audit log entry"
        verbose_name_plural = "audit log"
        indexes = [
            models.Index(fields=["action", "created_at"]),
        ]

    def __str__(self):
        who = self.actor_label or (self.actor and self.actor.username) or "system"
        return f"{self.get_action_display()} by {who} @ {self.created_at:%Y-%m-%d %H:%M}"

"""
Inventory stock operations.

All stock changes flow through :func:`apply_stock_movement`, which locks the
product row (``select_for_update``) inside a transaction. This makes concurrent
sales / receipts safe: two cashiers checking out the same item at the same time
can never corrupt the on-hand quantity or oversell below zero.
"""

from __future__ import annotations

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _

from .models import Product, StockMovement


class InsufficientStockError(ValidationError):
    """Raised when a stock-out would drive the balance negative."""


@transaction.atomic
def apply_stock_movement(
    product: Product,
    *,
    delta: Decimal,
    movement_type: str,
    reason: str = "",
    reference: str = "",
    user=None,
    allow_negative: bool = False,
) -> StockMovement:
    """Atomically adjust ``product`` stock by ``delta`` and record a movement.

    ``delta`` is signed: positive increases stock, negative decreases it.
    Returns the created :class:`StockMovement`. Raises
    :class:`InsufficientStockError` if the change would go negative (unless
    ``allow_negative`` is set, e.g. for corrective adjustments).
    """
    delta = Decimal(delta)
    if delta == 0:
        raise ValidationError(_("Stock movement quantity cannot be zero."))

    # Lock this product's row for the duration of the transaction.
    locked = Product.objects.select_for_update().get(pk=product.pk)

    new_quantity = locked.quantity_in_stock + delta
    if new_quantity < 0 and not allow_negative:
        raise InsufficientStockError(
            _("Not enough stock for %(name)s: have %(have)s, need %(delta)s.")
            % {
                "name": locked.name,
                "have": locked.quantity_in_stock,
                "delta": abs(delta),
            }
        )

    locked.quantity_in_stock = new_quantity
    locked.save(update_fields=["quantity_in_stock", "updated_at"])

    movement = StockMovement.objects.create(
        product=locked,
        movement_type=movement_type,
        quantity=delta,
        stock_after=new_quantity,
        reason=reason,
        reference=reference,
        created_by=user,
    )
    # Reflect the new value on the caller's instance too.
    product.quantity_in_stock = new_quantity
    return movement


def receive_stock(product, quantity, *, reason="", reference="", user=None):
    """Increase stock (purchase receipt, return-in, etc.)."""
    return apply_stock_movement(
        product,
        delta=abs(Decimal(quantity)),
        movement_type=StockMovement.Type.IN,
        reason=reason,
        reference=reference,
        user=user,
    )


def issue_stock(product, quantity, *, reason="", reference="", user=None):
    """Decrease stock (a sale). Refuses to oversell below zero."""
    return apply_stock_movement(
        product,
        delta=-abs(Decimal(quantity)),
        movement_type=StockMovement.Type.OUT,
        reason=reason,
        reference=reference,
        user=user,
    )


def adjust_stock(product, new_quantity, *, reason="", user=None):
    """Set stock to an exact counted value (manual correction / stock take)."""
    new_quantity = Decimal(new_quantity)
    if new_quantity < 0:
        raise ValidationError(_("Adjusted quantity cannot be negative."))
    delta = new_quantity - product.quantity_in_stock
    if delta == 0:
        return None
    return apply_stock_movement(
        product,
        delta=delta,
        movement_type=StockMovement.Type.ADJUSTMENT,
        reason=reason,
        user=user,
        allow_negative=True,
    )

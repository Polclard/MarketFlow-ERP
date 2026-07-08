"""Purchase order workflow operations."""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.inventory.services import receive_stock

from .models import PurchaseOrder


@transaction.atomic
def receive_purchase_order(po: PurchaseOrder, *, user=None) -> PurchaseOrder:
    """Receive every line of ``po`` into stock and close the order.

    Runs in a single transaction so stock is only credited if the whole
    receipt succeeds. The PO row is locked to prevent a double-receive if two
    staff members click "Receive" simultaneously.
    """
    locked = PurchaseOrder.objects.select_for_update().get(pk=po.pk)

    if locked.status == PurchaseOrder.Status.RECEIVED:
        raise ValidationError(_("This purchase order has already been received."))
    if locked.status == PurchaseOrder.Status.CANCELLED:
        raise ValidationError(_("A cancelled purchase order cannot be received."))

    items = list(locked.items.select_related("product"))
    if not items:
        raise ValidationError(_("Cannot receive a purchase order with no line items."))

    for item in items:
        receive_stock(
            item.product,
            item.quantity,
            reason="Purchase receipt",
            reference=locked.number,
            user=user,
        )
        # Update the product's cost price to the most recent purchase cost.
        if item.product.cost_price != item.unit_cost:
            item.product.cost_price = item.unit_cost
            item.product.save(update_fields=["cost_price", "updated_at"])

    locked.status = PurchaseOrder.Status.RECEIVED
    locked.received_at = timezone.now()
    locked.received_by = user
    locked.save(update_fields=["status", "received_at", "received_by", "updated_at"])
    return locked


@transaction.atomic
def cancel_purchase_order(po: PurchaseOrder, *, user=None) -> PurchaseOrder:
    locked = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
    if not locked.can_cancel:
        raise ValidationError(_("This purchase order can no longer be cancelled."))
    locked.status = PurchaseOrder.Status.CANCELLED
    locked.save(update_fields=["status", "updated_at"])
    return locked

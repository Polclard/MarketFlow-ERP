"""
Sales / POS business logic.

``create_sale`` is the single, transactional entry point for completing a
checkout. Security & correctness properties:

* Prices and tax rates are read **from the database**, never trusted from the
  client — a tampered POST cannot change what an item costs.
* Each product row is locked with ``select_for_update`` so two concurrent
  checkouts of the same item cannot oversell or corrupt the stock level.
* The whole operation is atomic: if any line fails (e.g. insufficient stock)
  nothing is persisted — no half-finished sale, no phantom stock movement.
"""

from __future__ import annotations

from decimal import ROUND_DOWN, Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.inventory.models import Product, StockMovement

from .models import Customer, Invoice, Payment, Sale, SaleItem
from .money import q2

HUNDRED = Decimal("100")


class SaleError(ValidationError):
    pass


def _to_decimal(value, field):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise SaleError(_("Invalid numeric value for %(field)s.") % {"field": field})


def _to_int(value, field):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise SaleError(_("Invalid numeric value for %(field)s.") % {"field": field})


def points_earned_on(amount) -> int:
    """Whole loyalty points earned on ``amount`` of money spent.

    One point is worth one unit of currency, and the earn rate
    (:setting:`LOYALTY_POINTS_EARN_PERCENT`) is a small percentage of spend.
    Rounded **down** so the store never awards more value than it should.
    """
    percent = _to_decimal(getattr(settings, "LOYALTY_POINTS_EARN_PERCENT", "1"), "earn rate")
    if percent <= 0 or amount <= 0:
        return 0
    return int((Decimal(amount) * percent / HUNDRED).to_integral_value(rounding=ROUND_DOWN))


@transaction.atomic
def create_sale(
    *,
    cashier,
    lines,
    payment_method=Sale.PaymentMethod.CASH,
    amount_tendered=Decimal("0.00"),
    discount_total=Decimal("0.00"),
    customer=None,
    due_date=None,
    points_redeemed=0,
):
    """Create a completed sale from ``lines`` (list of ``{product_id, quantity}``).

    Returns the persisted :class:`Sale` (with its :class:`Invoice`).
    """
    if not lines:
        raise SaleError(_("Cannot complete a sale with an empty cart."))

    discount_total = q2(_to_decimal(discount_total, "discount"))
    if discount_total < 0:
        raise SaleError(_("Discount cannot be negative."))

    amount_tendered = q2(_to_decimal(amount_tendered, "amount tendered"))
    if amount_tendered < 0:
        raise SaleError(_("Amount tendered cannot be negative."))

    points_redeemed = _to_int(points_redeemed, "points")
    if points_redeemed < 0:
        raise SaleError(_("Points redeemed cannot be negative."))

    # Lock the customer row for the life of the transaction so a card's points
    # can't be spent twice by two simultaneous checkouts.
    locked_customer = None
    if customer is not None:
        locked_customer = Customer.objects.select_for_update().get(pk=customer.pk)
    if points_redeemed and locked_customer is None:
        raise SaleError(_("A customer with a store card is required to redeem points."))
    if points_redeemed and points_redeemed > locked_customer.loyalty_points:
        raise SaleError(
            _("Not enough points on the card: available %(have)s, requested %(want)s.")
            % {"have": locked_customer.loyalty_points, "want": points_redeemed}
        )

    # Create the sale shell first so line items and stock movements can
    # reference its document number.
    sale = Sale.objects.create(
        cashier=cashier,
        customer=customer,
        payment_method=payment_method,
        status=Sale.Status.COMPLETED,
    )

    subtotal = Decimal("0.00")
    tax_total = Decimal("0.00")

    # Collapse duplicate product ids so a product locks / decrements once.
    quantities: dict[int, Decimal] = {}
    for raw in lines:
        try:
            pid = int(raw["product_id"])
        except (KeyError, TypeError, ValueError):
            raise SaleError(_("Malformed cart line."))
        qty = _to_decimal(raw.get("quantity", 0), "quantity")
        if qty <= 0:
            raise SaleError(_("Quantities must be greater than zero."))
        quantities[pid] = quantities.get(pid, Decimal("0")) + qty

    for pid, qty in quantities.items():
        try:
            # Lock the product row for the life of the transaction.
            product = Product.objects.select_for_update().get(pk=pid, is_active=True)
        except Product.DoesNotExist:
            raise SaleError(_("Product %(id)s is unavailable.") % {"id": pid})

        new_stock = product.quantity_in_stock - qty
        if new_stock < 0:
            raise SaleError(
                _("Not enough stock for %(name)s: have %(have)s, requested %(qty)s.")
                % {
                    "name": product.display_name,
                    "have": product.quantity_in_stock,
                    "qty": qty,
                }
            )

        unit_price = product.sale_price
        tax_rate = product.tax_rate
        line_subtotal = q2(unit_price * qty)
        line_tax = q2(line_subtotal * tax_rate / HUNDRED)
        line_total = q2(line_subtotal + line_tax)

        subtotal += line_subtotal
        tax_total += line_tax

        # Decrement stock and record the movement (append-only ledger).
        product.quantity_in_stock = new_stock
        product.save(update_fields=["quantity_in_stock", "updated_at"])
        StockMovement.objects.create(
            product=product,
            movement_type=StockMovement.Type.OUT,
            quantity=-qty,
            stock_after=new_stock,
            reason="Sale",
            reference=sale.number,
            created_by=cashier,
        )

        SaleItem.objects.create(
            sale=sale,
            product=product,
            product_name=product.name,
            sku=product.sku,
            quantity=qty,
            unit_price=unit_price,
            tax_rate=tax_rate,
            line_subtotal=line_subtotal,
            line_tax=line_tax,
            line_total=line_total,
        )

    subtotal = q2(subtotal)
    tax_total = q2(tax_total)
    gross = subtotal + tax_total
    if discount_total > gross:
        raise SaleError(_("Discount cannot exceed the sale total."))
    total = q2(gross - discount_total)

    is_credit = payment_method == Sale.PaymentMethod.CREDIT

    # Store-card points are pre-paid value: one point clears one unit of the
    # amount due. They can never clear more than the sale is worth.
    points_value = q2(Decimal(points_redeemed))
    if points_value > total:
        raise SaleError(
            _("Cannot redeem more points (%(points)s) than the sale total (%(total)s).")
            % {"points": points_redeemed, "total": total}
        )
    amount_due = q2(total - points_value)  # what still has to be paid in money

    if not is_credit and amount_tendered < amount_due:
        raise SaleError(
            _("Amount tendered (%(tendered)s) is less than the amount due (%(due)s).")
            % {"tendered": amount_tendered, "due": amount_due}
        )

    change_due = q2(amount_tendered - amount_due) if not is_credit else Decimal("0.00")

    # Award points on the money value of the goods (the total net of points
    # redeemed), so points can never breed more points.
    points_earned = points_earned_on(amount_due) if locked_customer is not None else 0

    sale.subtotal = subtotal
    sale.tax_total = tax_total
    sale.discount_total = discount_total
    sale.total = total
    sale.amount_tendered = amount_tendered
    sale.change_due = change_due
    sale.points_redeemed = points_redeemed
    sale.points_earned = points_earned
    sale.save(
        update_fields=[
            "subtotal", "tax_total", "discount_total",
            "total", "amount_tendered", "change_due",
            "points_redeemed", "points_earned",
        ]
    )

    # Move the customer's balance: spend the redeemed points, credit the earned.
    if locked_customer is not None and (points_redeemed or points_earned):
        locked_customer.loyalty_points = (
            locked_customer.loyalty_points - points_redeemed + points_earned
        )
        locked_customer.save(update_fields=["loyalty_points"])

    # Generate the invoice / receipt. Money paid up front settles a cash sale in
    # full; a credit sale owes the remainder. Points settle their share now.
    money_paid_now = amount_due if not is_credit else min(amount_tendered, amount_due)
    amount_paid = q2(money_paid_now + points_value)
    invoice = Invoice(
        sale=sale,
        issued_at=timezone.now(),
        due_date=due_date if is_credit else None,
        amount_paid=amount_paid,
        billing_name=customer.name if customer else "Walk-in customer",
        billing_address=customer.address if customer else "",
    )
    invoice.recompute_status()
    invoice.save()

    # Record the tender split so the payment ledger reconciles with amount_paid.
    if points_value > 0:
        Payment.objects.create(
            invoice=invoice,
            amount=points_value,
            method=Sale.PaymentMethod.POINTS,
            received_by=cashier,
        )
    if money_paid_now > 0:
        Payment.objects.create(
            invoice=invoice,
            amount=money_paid_now,
            method=payment_method,
            received_by=cashier,
        )

    return sale


@transaction.atomic
def void_sale(sale: Sale, *, user, reason: str):
    """Void a completed sale and return its items to stock, atomically."""
    locked = Sale.objects.select_for_update().get(pk=sale.pk)
    if locked.status == Sale.Status.VOIDED:
        raise SaleError(_("This sale has already been voided."))
    if not reason.strip():
        raise SaleError(_("A reason is required to void a sale."))

    for item in locked.items.select_related("product"):
        product = Product.objects.select_for_update().get(pk=item.product_id)
        new_stock = product.quantity_in_stock + item.quantity
        product.quantity_in_stock = new_stock
        product.save(update_fields=["quantity_in_stock", "updated_at"])
        StockMovement.objects.create(
            product=product,
            movement_type=StockMovement.Type.IN,
            quantity=item.quantity,
            stock_after=new_stock,
            reason="Sale voided",
            reference=locked.number,
            created_by=user,
        )

    # Reverse any loyalty points: give back what was redeemed and claw back what
    # was earned, so voiding leaves the card exactly as it was before the sale.
    if locked.customer_id and (locked.points_redeemed or locked.points_earned):
        card = Customer.objects.select_for_update().get(pk=locked.customer_id)
        restored = card.loyalty_points + locked.points_redeemed - locked.points_earned
        card.loyalty_points = max(restored, 0)
        card.save(update_fields=["loyalty_points"])

    locked.status = Sale.Status.VOIDED
    locked.voided_at = timezone.now()
    locked.voided_by = user
    locked.void_reason = reason.strip()[:255]
    locked.save(update_fields=["status", "voided_at", "voided_by", "void_reason"])

    # Mark the invoice unpaid/void-of-value.
    invoice = getattr(locked, "invoice", None)
    if invoice is not None:
        invoice.status = Invoice.Status.UNPAID
        invoice.amount_paid = Decimal("0.00")
        invoice.save(update_fields=["status", "amount_paid"])

    return locked


@transaction.atomic
def record_payment(invoice: Invoice, *, amount, method, user, reference=""):
    """Record a payment against an invoice (for credit / partially paid sales)."""
    amount = q2(_to_decimal(amount, "amount"))
    if amount <= 0:
        raise SaleError(_("Payment amount must be greater than zero."))

    locked = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if locked.sale.status == Sale.Status.VOIDED:
        raise SaleError(_("Cannot record a payment against a voided sale."))

    remaining = locked.balance_due
    if amount > remaining:
        raise SaleError(
            _("Payment exceeds the outstanding balance (%(balance)s).")
            % {"balance": remaining}
        )

    Payment.objects.create(
        invoice=locked,
        amount=amount,
        method=method,
        reference=reference[:100],
        received_by=user,
    )
    locked.amount_paid = q2(locked.amount_paid + amount)
    locked.recompute_status()
    locked.save(update_fields=["amount_paid", "status"])
    return locked

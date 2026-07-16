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
from django.db import IntegrityError, transaction
from django.db.models import (
    Count,
    DecimalField,
    ExpressionWrapper,
    F,
    Q,
    Sum,
)
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.inventory.models import Product, StockMovement

from .models import (
    CashDrawerShift,
    CashMovement,
    Customer,
    Invoice,
    Payment,
    Sale,
    SaleItem,
    SaleReturn,
    SaleReturnItem,
)
from .money import q2

HUNDRED = Decimal("100")
ZERO = Decimal("0.00")
# A wide money field for aggregations, matching the reports app.
_money = DecimalField(max_digits=16, decimal_places=2)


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
    shift=None,
):
    """Create a completed sale from ``lines`` (list of ``{product_id, quantity}``).

    Returns the persisted :class:`Sale` (with its :class:`Invoice`).

    ``shift`` optionally attaches the sale to the cashier's open till session so
    the drawer can reconcile the cash it brought in. It is entirely optional —
    when ``None`` the sale completes exactly as before.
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
        shift=shift,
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
def create_return(
    sale: Sale,
    *,
    user,
    lines,
    refund_method=Sale.PaymentMethod.CASH,
    reason: str,
    shift=None,
):
    """Return specific line items from a completed sale, atomically.

    ``lines`` is a list of ``{"sale_item_id": int, "quantity": <number>}``.
    Unlike :func:`void_sale`, which reverses the whole sale, this restocks only
    the returned units, issues a refund via ``refund_method``, and records a
    linked credit note (:class:`SaleReturn`). The original sale is kept intact
    for audit.

    Safety mirrors ``void_sale``: the sale row is locked for the life of the
    transaction so two concurrent returns can't draw the same line down past
    what was sold, each product row is locked before it is restocked, and the
    whole operation is atomic — a bad line rolls the entire refund back.
    """
    if not reason or not reason.strip():
        raise SaleError(_("A reason is required to process a return."))
    if not lines:
        raise SaleError(_("Select at least one item to return."))
    if refund_method not in Sale.PaymentMethod.values:
        raise SaleError(_("Invalid refund method."))

    # Lock the sale for the life of the transaction (as void does).
    locked = Sale.objects.select_for_update().get(pk=sale.pk)
    if locked.is_voided:
        raise SaleError(
            _("A voided sale cannot be returned; it was already reversed in full.")
        )

    # Collapse duplicate line ids so each sold line is drawn down once.
    requested: dict[int, Decimal] = {}
    for raw in lines:
        try:
            item_id = int(raw["sale_item_id"])
        except (KeyError, TypeError, ValueError):
            raise SaleError(_("Malformed return line."))
        qty = _to_decimal(raw.get("quantity", 0), "quantity")
        if qty <= 0:
            raise SaleError(_("Return quantities must be greater than zero."))
        requested[item_id] = requested.get(item_id, Decimal("0")) + qty

    sold_items = {item.pk: item for item in locked.items.select_related("product")}

    # Discount proration: refund each line its share of any sale-level discount,
    # so returning every unit refunds exactly the sale total and never more.
    gross_sale = locked.subtotal + locked.tax_total
    discount_ratio = (
        locked.discount_total / gross_sale if gross_sale > 0 else Decimal("0")
    )

    # Create the credit note shell first so line items and stock movements can
    # reference its number.
    sale_return = SaleReturn.objects.create(
        sale=locked,
        refund_method=refund_method,
        reason=reason.strip()[:255],
        shift=shift,
        processed_by=user,
    )

    subtotal = Decimal("0.00")
    tax_total = Decimal("0.00")
    discount_total = Decimal("0.00")

    for item_id, qty in requested.items():
        item = sold_items.get(item_id)
        if item is None:
            raise SaleError(_("That line item does not belong to this sale."))
        remaining = item.returnable_quantity  # sold − already returned (≥ 0)
        if qty > remaining:
            raise SaleError(
                _("Cannot return %(qty)s of %(name)s: only %(left)s left to return.")
                % {"qty": qty, "name": item.display_name, "left": remaining}
            )

        # Lock the product row, restock, and record the movement (append-only).
        product = Product.objects.select_for_update().get(pk=item.product_id)
        new_stock = product.quantity_in_stock + qty
        product.quantity_in_stock = new_stock
        product.save(update_fields=["quantity_in_stock", "updated_at"])
        StockMovement.objects.create(
            product=product,
            movement_type=StockMovement.Type.IN,
            quantity=qty,
            stock_after=new_stock,
            reason="Sale return",
            reference=sale_return.number,
            created_by=user,
        )

        # Refund the line at the price actually charged, less its share of the
        # sale discount.
        line_subtotal = q2(item.unit_price * qty)
        line_tax = q2(line_subtotal * item.tax_rate / HUNDRED)
        line_gross = line_subtotal + line_tax
        line_discount = q2(line_gross * discount_ratio)
        line_total = q2(line_gross - line_discount)

        subtotal += line_subtotal
        tax_total += line_tax
        discount_total += line_discount

        SaleReturnItem.objects.create(
            sale_return=sale_return,
            sale_item=item,
            product=product,
            product_name=item.product_name,
            sku=item.sku,
            quantity=qty,
            unit_price=item.unit_price,
            tax_rate=item.tax_rate,
            line_subtotal=line_subtotal,
            line_tax=line_tax,
            line_total=line_total,
        )

    subtotal = q2(subtotal)
    tax_total = q2(tax_total)
    discount_total = q2(discount_total)
    total = q2(subtotal + tax_total - discount_total)

    # Loyalty points. A refund may be handed back as store-card points ("points
    # reversal"); independently, points that were *earned* on the goods now
    # returned are clawed back so a return can't leave phantom points behind.
    points_refunded = 0
    points_reversed = 0
    card = None
    if locked.customer_id:
        card = Customer.objects.select_for_update().get(pk=locked.customer_id)

    if refund_method == Sale.PaymentMethod.POINTS:
        if card is None:
            raise SaleError(
                _("A customer with a store card is required for a points refund.")
            )
        # 1 point = 1 денар; floor so a refund never mints more value than it's worth.
        points_refunded = int(total.to_integral_value(rounding=ROUND_DOWN))

    if card is not None and locked.points_earned:
        # Never claw back more than was earned on the sale, across all returns.
        already_reversed = (
            locked.returns.exclude(pk=sale_return.pk)
            .aggregate(q=Coalesce(Sum("points_reversed"), 0))["q"]
        )
        remaining_earned = max(locked.points_earned - already_reversed, 0)
        points_reversed = min(points_earned_on(total), remaining_earned)

    if card is not None and (points_refunded or points_reversed):
        card.loyalty_points = max(
            card.loyalty_points + points_refunded - points_reversed, 0
        )
        card.save(update_fields=["loyalty_points"])

    sale_return.subtotal = subtotal
    sale_return.tax_total = tax_total
    sale_return.discount_total = discount_total
    sale_return.total = total
    sale_return.points_refunded = points_refunded
    sale_return.points_reversed = points_reversed
    sale_return.save(
        update_fields=[
            "subtotal", "tax_total", "discount_total", "total",
            "points_refunded", "points_reversed",
        ]
    )

    return sale_return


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


# --- Cash drawer / till sessions -------------------------------------------
@transaction.atomic
def open_shift(*, cashier, register_name="", opening_float=Decimal("0.00"), note=""):
    """Open a till session for ``cashier`` with a starting cash float.

    A cashier may only have one drawer open at a time. The check here gives a
    clear error; the model's partial unique index is the race-proof backstop.
    """
    opening_float = q2(_to_decimal(opening_float, "opening float"))
    if opening_float < 0:
        raise SaleError(_("Opening float cannot be negative."))

    if CashDrawerShift.open_for(cashier) is not None:
        raise SaleError(
            _("You already have an open till session. Close it before opening another.")
        )

    register_name = (register_name or "").strip()[:50] or "Main register"
    try:
        shift = CashDrawerShift.objects.create(
            cashier=cashier,
            register_name=register_name,
            opening_float=opening_float,
            opening_note=(note or "").strip()[:255],
            status=CashDrawerShift.Status.OPEN,
        )
    except IntegrityError:
        # Two concurrent opens slipped past the check above; the DB stopped it.
        raise SaleError(
            _("You already have an open till session. Close it before opening another.")
        )
    return shift


@transaction.atomic
def record_cash_movement(shift, *, movement_type, amount, reason, user):
    """Record a manual cash paid-in / paid-out against an open drawer."""
    locked = CashDrawerShift.objects.select_for_update().get(pk=shift.pk)
    if not locked.is_open:
        raise SaleError(_("Cannot record cash movements on a closed till session."))
    if movement_type not in (CashMovement.Type.IN, CashMovement.Type.OUT):
        raise SaleError(_("Invalid cash movement type."))
    amount = q2(_to_decimal(amount, "amount"))
    if amount <= 0:
        raise SaleError(_("Cash movement amount must be greater than zero."))
    reason = (reason or "").strip()
    if not reason:
        raise SaleError(_("A reason is required for a cash movement."))
    return CashMovement.objects.create(
        shift=locked,
        movement_type=movement_type,
        amount=amount,
        reason=reason[:255],
        created_by=user,
    )


@transaction.atomic
def close_shift(shift, *, counted_amount, user, note=""):
    """Close a till session, reconciling the counted cash against expected.

    Snapshots the expected cash and the resulting over/short onto the row so the
    Z report stays reproducible even if a sale is voided afterwards.
    """
    locked = CashDrawerShift.objects.select_for_update().get(pk=shift.pk)
    if not locked.is_open:
        raise SaleError(_("This till session is already closed."))

    counted_amount = q2(_to_decimal(counted_amount, "counted amount"))
    if counted_amount < 0:
        raise SaleError(_("Counted amount cannot be negative."))

    summary = compute_shift_summary(locked)
    expected = summary["expected_cash"]

    locked.counted_amount = counted_amount
    locked.expected_cash = expected
    locked.over_short = q2(counted_amount - expected)
    locked.closing_note = (note or "").strip()[:255]
    locked.status = CashDrawerShift.Status.CLOSED
    locked.closed_at = timezone.now()
    locked.closed_by = user
    locked.save(
        update_fields=[
            "counted_amount", "expected_cash", "over_short",
            "closing_note", "status", "closed_at", "closed_by",
        ]
    )
    return locked


def compute_shift_summary(shift):
    """Return the end-of-day (Z-report) figures for ``shift``.

    Derived live from the sales linked to the session, so it works for an open
    drawer (a running total) and a closed one alike. For a *closed* shift the
    stored ``expected_cash`` / ``over_short`` snapshot is authoritative — the
    caller should prefer those for the locked reconciliation — while the
    descriptive breakdown (tenders, discounts, voids) is recomputed here.
    """
    sales = shift.sales.all()
    completed = sales.filter(status=Sale.Status.COMPLETED)
    voided = sales.filter(status=Sale.Status.VOIDED)

    # Money actually collected on a sale = tendered − change. For a cash sale
    # this is what stays in the drawer; for card/mobile it is the amount due;
    # for an unpaid credit sale it is whatever (if anything) was handed over.
    net_collected = ExpressionWrapper(
        F("amount_tendered") - F("change_due"), output_field=_money
    )

    totals = completed.aggregate(
        gross_sales=Coalesce(Sum("total"), ZERO, output_field=_money),
        discount_total=Coalesce(Sum("discount_total"), ZERO, output_field=_money),
        tax_total=Coalesce(Sum("tax_total"), ZERO, output_field=_money),
        count=Count("id"),
        points_redeemed=Coalesce(Sum("points_redeemed"), 0),
        points_earned=Coalesce(Sum("points_earned"), 0),
    )
    void_agg = voided.aggregate(
        count=Count("id"),
        total=Coalesce(Sum("total"), ZERO, output_field=_money),
    )

    # Tender breakdown: money collected, grouped by payment method.
    method_labels = dict(Sale.PaymentMethod.choices)
    tenders = [
        {
            "method": row["payment_method"],
            "label": method_labels.get(row["payment_method"], row["payment_method"]),
            "count": row["count"],
            "amount": q2(row["amount"]),
        }
        for row in (
            completed.values("payment_method")
            .annotate(
                count=Count("id"),
                amount=Coalesce(Sum(net_collected), ZERO, output_field=_money),
            )
            .order_by("-amount")
        )
    ]
    # Store-card points settle part of a sale too; show them as their own line.
    points_redeemed = totals["points_redeemed"] or 0
    if points_redeemed:
        tenders.append(
            {
                "method": Sale.PaymentMethod.POINTS,
                "label": method_labels.get(Sale.PaymentMethod.POINTS),
                "count": None,
                "amount": q2(Decimal(points_redeemed)),
            }
        )

    # Cash reconciliation.
    cash = completed.filter(payment_method=Sale.PaymentMethod.CASH).aggregate(
        tendered=Coalesce(Sum("amount_tendered"), ZERO, output_field=_money),
        change=Coalesce(Sum("change_due"), ZERO, output_field=_money),
    )
    cash_tendered = q2(cash["tendered"])
    change_given = q2(cash["change"])
    cash_sales = q2(cash_tendered - change_given)

    mv = shift.movements.aggregate(
        paid_in=Coalesce(
            Sum("amount", filter=Q(movement_type=CashMovement.Type.IN)),
            ZERO, output_field=_money,
        ),
        paid_out=Coalesce(
            Sum("amount", filter=Q(movement_type=CashMovement.Type.OUT)),
            ZERO, output_field=_money,
        ),
    )
    paid_in = q2(mv["paid_in"])
    paid_out = q2(mv["paid_out"])

    # Returns refunded on this drawer. Cash refunds leave the drawer, so they
    # reduce the expected cash; refunds paid by any other tender (card, points,
    # store credit) don't touch the till but are still reported.
    refunds = shift.returns.aggregate(
        count=Count("id"),
        refunded=Coalesce(Sum("total"), ZERO, output_field=_money),
        cash=Coalesce(
            Sum("total", filter=Q(refund_method=Sale.PaymentMethod.CASH)),
            ZERO, output_field=_money,
        ),
    )
    refund_count = refunds["count"]
    refund_total = q2(refunds["refunded"])
    cash_refunds = q2(refunds["cash"])

    opening_float = q2(shift.opening_float)
    expected_cash = q2(opening_float + cash_sales + paid_in - paid_out - cash_refunds)

    return {
        "opening_float": opening_float,
        "gross_sales": q2(totals["gross_sales"]),
        "sale_count": totals["count"],
        "discount_total": q2(totals["discount_total"]),
        "tax_total": q2(totals["tax_total"]),
        "points_redeemed": points_redeemed,
        "points_earned": totals["points_earned"] or 0,
        "void_count": void_agg["count"],
        "void_total": q2(void_agg["total"]),
        "refund_count": refund_count,
        "refund_total": refund_total,
        "cash_refunds": cash_refunds,
        "tenders": tenders,
        "cash_tendered": cash_tendered,
        "change_given": change_given,
        "cash_sales": cash_sales,
        "paid_in": paid_in,
        "paid_out": paid_out,
        "expected_cash": expected_cash,
    }

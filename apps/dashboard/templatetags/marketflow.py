from decimal import Decimal, InvalidOperation

from django import template
from django.conf import settings

register = template.Library()


@register.filter(name="currency")
def currency(value):
    """Format a numeric value as store currency, e.g. ``$1,234.50``."""
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        amount = Decimal("0")
    symbol = getattr(settings, "STORE_CURRENCY_SYMBOL", "$")
    return f"{symbol}{amount:,.2f}"


@register.filter(name="qty")
def qty(value):
    """Format a quantity, trimming trailing zeros (12.000 -> 12, 1.500 -> 1.5)."""
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        return value
    normalized = amount.normalize()
    # Avoid scientific notation for whole numbers like 1E+1.
    if normalized == normalized.to_integral_value():
        return str(normalized.quantize(Decimal("1")))
    return str(normalized)


@register.filter(name="badge_class")
def badge_class(status):
    """Map a status string to a CSS badge modifier."""
    mapping = {
        "completed": "badge-success",
        "paid": "badge-success",
        "received": "badge-success",
        "ordered": "badge-info",
        "draft": "badge-muted",
        "unpaid": "badge-danger",
        "voided": "badge-danger",
        "cancelled": "badge-danger",
        "partial": "badge-warning",
    }
    return mapping.get(str(status).lower(), "badge-muted")

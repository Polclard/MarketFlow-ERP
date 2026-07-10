from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django import template
from django.conf import settings
from django.utils.translation import get_language

register = template.Library()


def active_currency():
    """Return ``(code, symbol, symbol_after, decimals)`` for the active language.

    Public helper so views / context processors format money the exact same
    way the ``currency`` filter does (avoids the POS drifting to a fixed ``$``).
    ``decimals`` is the number of minor-unit places to show — 2 for the dollar,
    0 for the Macedonian denar (which has no sub-unit).
    """
    mapping = getattr(settings, "CURRENCY_BY_LANGUAGE", {})
    lang = (get_language() or "en").split("-")[0]
    default = (
        getattr(settings, "STORE_CURRENCY", "USD"),
        getattr(settings, "STORE_CURRENCY_SYMBOL", "$"),
        False,
        2,
    )
    config = mapping.get(lang, mapping.get("en", default))
    # Tolerate legacy 3-tuples (no explicit decimals) by defaulting to cents.
    if len(config) < 4:
        config = (*config, 2)
    return config


# Backwards-compatible private alias.
_currency_config = active_currency


@register.filter(name="currency")
def currency(value):
    """Format a value as the active language's currency.

    English: ``$1,234.50`` · Macedonian: ``1.235 ден`` (the denar is a whole
    number — see :func:`active_currency`).
    """
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        amount = Decimal("0")

    _code, symbol, symbol_after, decimals = _currency_config()
    symbol = str(symbol)
    # Round to the currency's precision so a denar never shows a fractional part.
    amount = amount.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)

    if symbol_after:
        # Macedonian grouping: "." for thousands, "," for decimals. Swap the
        # en-style separators via a neutral placeholder token.
        formatted = (
            f"{amount:,.{decimals}f}"
            .replace(",", "\x00")   # thousands sep -> placeholder
            .replace(".", ",")      # decimal point -> comma
            .replace("\x00", ".")   # placeholder -> dot
        )
        return f"{formatted} {symbol}"
    return f"{symbol}{amount:,.{decimals}f}"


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


@register.filter(name="elided_pages")
def elided_pages(page_obj, on_each_side=2):
    """Return a compact page range (with ellipsis sentinels) around the current
    page, so pagination controls stay small even with thousands of pages.

    Wraps ``Paginator.get_elided_page_range`` — which needs the current page
    number as an argument — so it can be used straight from a template:
    ``{% for num in page_obj|elided_pages %}``.
    """
    try:
        paginator = page_obj.paginator
        return paginator.get_elided_page_range(
            page_obj.number, on_each_side=on_each_side, on_ends=1
        )
    except (AttributeError, TypeError):
        return []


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

"""Money helpers — currency-aware rounding across the sales app.

The number of minor-unit decimal places follows the active language's
currency (see ``settings.CURRENCY_BY_LANGUAGE``). US dollars round to cents,
while the Macedonian denar — whose smallest unit is 1 ден — rounds to whole
numbers, so every price, tax and total is calculated as an integer.
"""

from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.utils.translation import get_language

DEFAULT_DECIMALS = 2


def currency_decimals() -> int:
    """Minor-unit decimal places for the active language's currency."""
    mapping = getattr(settings, "CURRENCY_BY_LANGUAGE", {})
    lang = (get_language() or "en").split("-")[0]
    config = mapping.get(lang) or mapping.get("en")
    if config and len(config) >= 4:
        return int(config[3])
    return DEFAULT_DECIMALS


def money_quantum(decimals: int | None = None) -> Decimal:
    """Smallest representable amount, e.g. ``Decimal('0.01')`` or ``Decimal('1')``."""
    if decimals is None:
        decimals = currency_decimals()
    return Decimal(1).scaleb(-decimals)


def quantize_money(value, decimals: int | None = None) -> Decimal:
    """Quantize a numeric value to the active currency's precision (HALF_UP)."""
    return Decimal(value).quantize(money_quantum(decimals), rounding=ROUND_HALF_UP)


# Backwards-compatible name. Historically this always quantized to 2 places;
# it is now currency-aware (2 places for the dollar, 0 for the denar).
q2 = quantize_money

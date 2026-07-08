"""Money helpers — consistent 2-decimal rounding across the sales app."""

from decimal import ROUND_HALF_UP, Decimal

TWO_PLACES = Decimal("0.01")


def q2(value) -> Decimal:
    """Quantize a numeric value to 2 decimal places (banker-safe HALF_UP)."""
    return Decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

from django.conf import settings


def store_settings(request):
    """Expose store branding / currency to every template."""
    return {
        "STORE_NAME": settings.STORE_NAME,
        "STORE_CURRENCY": settings.STORE_CURRENCY,
        "STORE_CURRENCY_SYMBOL": settings.STORE_CURRENCY_SYMBOL,
    }

from django.conf import settings

from apps.dashboard.templatetags.marketflow import active_currency


def store_settings(request):
    """Expose store branding / currency to every template.

    ``CURRENCY_SYMBOL`` / ``CURRENCY_SYMBOL_AFTER`` follow the *active language*
    (English → ``$`` before the amount, Macedonian → ``ден`` after it) so
    client-side screens like the POS format money the same way the ``currency``
    filter does on the server. ``STORE_CURRENCY_SYMBOL`` stays as the raw
    configured symbol for anything that needs it.
    """
    _code, symbol, symbol_after, decimals = active_currency()
    return {
        "STORE_NAME": settings.STORE_NAME,
        "STORE_CURRENCY": settings.STORE_CURRENCY,
        "STORE_CURRENCY_SYMBOL": settings.STORE_CURRENCY_SYMBOL,
        "CURRENCY_SYMBOL": symbol,
        "CURRENCY_SYMBOL_AFTER": symbol_after,
        # Number of decimal places the POS JS should round / display money to.
        "CURRENCY_DECIMALS": decimals,
    }

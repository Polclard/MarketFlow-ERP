"""Template context processors for accounts / navigation."""

from __future__ import annotations

from django.utils.translation import gettext_lazy as _

from .permissions import Capability


def navigation(request):
    """
    Expose a capability-filtered navigation structure and the CSP nonce.

    Templates render only the nav items the current user is allowed to see, so
    the UI never advertises actions the backend would reject anyway. Each item
    carries a set of view-name prefixes used to highlight the active section.
    """
    user = getattr(request, "user", None)

    def can(cap):
        return bool(user and user.is_authenticated and user.has_capability(cap))

    # (label, url_name, icon, capability, active-prefixes)
    definitions = [
        (_("Dashboard"), "dashboard:home", "▦", None, ["dashboard:"]),
        (_("Point of Sale"), "sales:pos", "🛒", Capability.PROCESS_SALES,
         ["sales:pos", "sales:checkout", "sales:product_search"]),
        (_("Sales"), "sales:sale_list", "🧾", Capability.VIEW_SALES,
         ["sales:sale_"]),
        (_("Cash Drawer"), "sales:shift_list", "💵",
         (Capability.MANAGE_CASH_DRAWER, Capability.VIEW_CASH_REPORTS),
         ["sales:shift_"]),
        (_("Invoices"), "sales:invoice_list", "📄", Capability.VIEW_INVOICES,
         ["sales:invoice_"]),
        (_("Customers"), "sales:customer_list", "👥", Capability.MANAGE_CUSTOMERS,
         ["sales:customer_"]),
        (_("Inventory"), "inventory:product_list", "📦", Capability.VIEW_INVENTORY,
         ["inventory:product_", "inventory:stock_"]),
        (_("Categories"), "inventory:category_list", "🏷", Capability.MANAGE_INVENTORY,
         ["inventory:category_"]),
        (_("Suppliers"), "purchasing:supplier_list", "🚚", Capability.VIEW_PURCHASING,
         ["purchasing:supplier_"]),
        (_("Purchase Orders"), "purchasing:po_list", "📋", Capability.VIEW_PURCHASING,
         ["purchasing:po_"]),
        (_("Reports"), "reports:index", "📈", Capability.VIEW_REPORTS,
         ["reports:"]),
        (_("Users"), "accounts:user_list", "🛡", Capability.MANAGE_USERS,
         ["accounts:user_"]),
        (_("Audit Log"), "accounts:audit_log", "🕓", Capability.VIEW_AUDIT_LOG,
         ["accounts:audit_"]),
    ]

    current = getattr(request, "resolver_match", None)
    current_view = current.view_name if current else ""

    nav = []
    for label, url_name, icon, cap, prefixes in definitions:
        if cap is None:
            # Items with no capability (e.g. Dashboard) show to any signed-in user.
            if not (user and user.is_authenticated):
                continue
        else:
            # ``cap`` may be a single capability or a tuple meaning "any of".
            caps = cap if isinstance(cap, (list, tuple, set)) else (cap,)
            if not any(can(c) for c in caps):
                continue
        active = any(current_view.startswith(p) for p in prefixes)
        nav.append({"label": label, "url": url_name, "icon": icon, "active": active})

    return {
        "main_nav": nav,
        "csp_nonce": getattr(request, "csp_nonce", ""),
    }

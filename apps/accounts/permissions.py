"""
Role-based access control (RBAC) for MarketFlow ERP.

Access is modelled as a small, explicit set of *capabilities*. Each role maps
to the capabilities it is allowed to exercise. Views and templates check
capabilities (never raw role strings) so that permissions stay centralized,
auditable, and easy to reason about during a security review.
"""

from __future__ import annotations

from django.utils.translation import gettext_lazy as _


class Role:
    """The roles an employee account can hold."""

    OWNER = "owner"
    MANAGER = "manager"
    CASHIER = "cashier"
    STOCK_CLERK = "stock_clerk"
    ACCOUNTANT = "accountant"

    CHOICES = [
        (OWNER, _("Owner / Administrator")),
        (MANAGER, _("Store manager")),
        (CASHIER, _("Cashier")),
        (STOCK_CLERK, _("Stock clerk")),
        (ACCOUNTANT, _("Accountant")),
    ]


class Capability:
    """Fine-grained permissions checked throughout the app."""

    VIEW_DASHBOARD = "view_dashboard"

    # User & access administration
    MANAGE_USERS = "manage_users"
    VIEW_AUDIT_LOG = "view_audit_log"

    # Inventory
    VIEW_INVENTORY = "view_inventory"
    MANAGE_INVENTORY = "manage_inventory"        # create/edit/delete products
    ADJUST_STOCK = "adjust_stock"                # manual stock corrections

    # Suppliers & purchasing
    VIEW_PURCHASING = "view_purchasing"
    MANAGE_SUPPLIERS = "manage_suppliers"
    MANAGE_PURCHASES = "manage_purchases"        # create/receive purchase orders

    # Sales & POS
    PROCESS_SALES = "process_sales"              # operate the POS
    VIEW_SALES = "view_sales"
    VOID_SALES = "void_sales"                    # cancel/refund a completed sale

    # Cash drawer / till sessions
    MANAGE_CASH_DRAWER = "manage_cash_drawer"    # open/close own shift, cash in/out
    VIEW_CASH_REPORTS = "view_cash_reports"      # oversee every cashier's Z reports

    # Invoicing
    VIEW_INVOICES = "view_invoices"
    MANAGE_INVOICES = "manage_invoices"          # record payments, edit invoices

    # Customers
    MANAGE_CUSTOMERS = "manage_customers"

    # Reporting
    VIEW_REPORTS = "view_reports"


# Every capability, used to grant the Owner full access without repetition.
_ALL = {
    getattr(Capability, name)
    for name in dir(Capability)
    if not name.startswith("_")
}

ROLE_CAPABILITIES: dict[str, set[str]] = {
    Role.OWNER: set(_ALL),
    Role.MANAGER: {
        Capability.VIEW_DASHBOARD,
        Capability.VIEW_AUDIT_LOG,
        Capability.VIEW_INVENTORY,
        Capability.MANAGE_INVENTORY,
        Capability.ADJUST_STOCK,
        Capability.VIEW_PURCHASING,
        Capability.MANAGE_SUPPLIERS,
        Capability.MANAGE_PURCHASES,
        Capability.PROCESS_SALES,
        Capability.VIEW_SALES,
        Capability.VOID_SALES,
        Capability.MANAGE_CASH_DRAWER,
        Capability.VIEW_CASH_REPORTS,
        Capability.VIEW_INVOICES,
        Capability.MANAGE_INVOICES,
        Capability.MANAGE_CUSTOMERS,
        Capability.VIEW_REPORTS,
    },
    Role.CASHIER: {
        Capability.VIEW_DASHBOARD,
        Capability.VIEW_INVENTORY,
        Capability.PROCESS_SALES,
        Capability.VIEW_SALES,
        Capability.MANAGE_CASH_DRAWER,
        Capability.VIEW_INVOICES,
        Capability.MANAGE_CUSTOMERS,
    },
    Role.STOCK_CLERK: {
        Capability.VIEW_DASHBOARD,
        Capability.VIEW_INVENTORY,
        Capability.MANAGE_INVENTORY,
        Capability.ADJUST_STOCK,
        Capability.VIEW_PURCHASING,
        Capability.MANAGE_PURCHASES,
    },
    Role.ACCOUNTANT: {
        Capability.VIEW_DASHBOARD,
        Capability.VIEW_INVENTORY,
        Capability.VIEW_PURCHASING,
        Capability.VIEW_SALES,
        Capability.VIEW_CASH_REPORTS,
        Capability.VIEW_INVOICES,
        Capability.MANAGE_INVOICES,
        Capability.VIEW_REPORTS,
        Capability.VIEW_AUDIT_LOG,
    },
}


def capabilities_for(role: str) -> set[str]:
    """Return the capability set granted to ``role`` (empty for unknown roles)."""
    return set(ROLE_CAPABILITIES.get(role, set()))

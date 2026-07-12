import logging
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import connection
from django.db.models import Count, DecimalField, F, Sum, Value
from django.db.models.functions import Coalesce, Greatest
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.generic import TemplateView

from apps.accounts.permissions import Capability
from apps.inventory.models import Product
from apps.sales.models import Invoice, Sale, SaleItem

logger = logging.getLogger(__name__)

ZERO = Decimal("0.00")
_money = DecimalField(max_digits=14, decimal_places=2)


class DashboardView(LoginRequiredMixin, TemplateView):
    template_name = "dashboard/home.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        now = timezone.localtime()
        today = now.date()
        month_start = today.replace(day=1)

        completed = Sale.objects.filter(status=Sale.Status.COMPLETED)

        # KPIs (sales) — only shown to users who may view sales.
        if user.has_capability(Capability.VIEW_SALES):
            today_qs = completed.filter(created_at__date=today)
            month_qs = completed.filter(created_at__date__gte=month_start)
            ctx["kpi_today_total"] = today_qs.aggregate(
                v=Coalesce(Sum("total"), ZERO, output_field=_money))["v"]
            ctx["kpi_today_count"] = today_qs.count()
            ctx["kpi_month_total"] = month_qs.aggregate(
                v=Coalesce(Sum("total"), ZERO, output_field=_money))["v"]
            ctx["recent_sales"] = completed.select_related("cashier", "customer")[:8]
            ctx["show_sales_kpis"] = True

        # KPIs (inventory)
        if user.has_capability(Capability.VIEW_INVENTORY):
            ctx["kpi_products"] = Product.objects.filter(is_active=True).count()
            ctx["low_stock"] = (
                Product.objects.low_stock().select_related("category")[:8]
            )
            ctx["kpi_low_stock_count"] = Product.objects.low_stock().count()
            ctx["show_inventory_kpis"] = True

        # Outstanding invoices — summed in the database so the dashboard stays
        # fast no matter how many unpaid invoices exist (no per-row Python loop).
        if user.has_capability(Capability.VIEW_INVOICES):
            outstanding = Invoice.objects.exclude(status=Invoice.Status.PAID).filter(
                sale__status=Sale.Status.COMPLETED
            )
            balance_due = Greatest(
                F("sale__total") - F("amount_paid"),
                Value(ZERO),
                output_field=_money,
            )
            agg = outstanding.aggregate(
                due=Coalesce(Sum(balance_due), ZERO, output_field=_money),
                count=Count("id"),
            )
            ctx["kpi_outstanding"] = agg["due"]
            ctx["kpi_outstanding_count"] = agg["count"]
            ctx["show_invoice_kpis"] = True

        # Top products this week (by revenue). Group by the live product so the
        # names shown follow the active language (the SaleItem snapshot is
        # always the English name captured at sale time).
        if user.has_capability(Capability.VIEW_REPORTS):
            week_ago = now - timedelta(days=7)
            top = list(
                SaleItem.objects.filter(
                    sale__status=Sale.Status.COMPLETED,
                    sale__created_at__gte=week_ago,
                )
                .values("product")
                .annotate(
                    qty=Sum("quantity"),
                    revenue=Coalesce(Sum("line_total"), ZERO, output_field=_money),
                )
                .order_by("-revenue")[:5]
            )
            products = {
                p.pk: p
                for p in Product.objects.filter(pk__in=[r["product"] for r in top])
            }
            for row in top:
                product = products.get(row["product"])
                row["product_name"] = product.display_name if product else "—"
            ctx["top_products"] = top

        return ctx


def health_check(request):
    """Lightweight liveness probe (no auth, no DB write)."""
    return JsonResponse({"status": "ok"})


def readiness_check(request):
    """Readiness probe: confirms the app can actually serve traffic.

    Where ``health_check`` only proves the process is up, this runs a trivial
    ``SELECT 1`` against the default database so load balancers and uptime
    monitors can tell "process alive" from "can serve traffic" — the DB pooler
    being down or migrations still pending both make the app unable to serve
    even though the process itself is happily running. Returns 503 when the
    database is unreachable so the instance is pulled out of rotation instead
    of serving errors to users.
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception as exc:  # noqa: BLE001 — any DB failure means "not ready"
        logger.warning("Readiness probe failed: database unreachable (%s)", exc)
        return JsonResponse({"status": "unavailable", "database": "down"}, status=503)
    return JsonResponse({"status": "ok", "database": "ok"})


# --- Error handlers --------------------------------------------------------
def error_403(request, exception=None):
    return render(request, "errors/403.html", status=403)


def error_404(request, exception=None):
    return render(request, "errors/404.html", status=404)


def error_500(request):
    return render(request, "errors/500.html", status=500)

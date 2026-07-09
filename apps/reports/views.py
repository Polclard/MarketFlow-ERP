from datetime import date, timedelta
from decimal import Decimal

from django.db.models import (
    Count,
    DecimalField,
    ExpressionWrapper,
    F,
    Sum,
)
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone
from django.utils.translation import get_language
from django.views.generic import TemplateView

from apps.accounts.mixins import CapabilityRequiredMixin
from apps.accounts.permissions import Capability
from apps.inventory.models import Product
from apps.sales.models import Sale, SaleItem

ZERO = Decimal("0.00")
_money = DecimalField(max_digits=16, decimal_places=2)


def _attach_product_names(rows):
    """Populate ``product_name`` (localized) and ``sku`` on aggregated rows.

    ``rows`` are dicts produced by ``.values("product").annotate(...)``. Names
    follow the active language via ``Product.display_name``; if a product is
    somehow missing we fall back to a dash so the report never breaks.
    """
    ids = [row["product"] for row in rows if row.get("product")]
    products = {p.pk: p for p in Product.objects.filter(pk__in=ids)}
    for row in rows:
        product = products.get(row.get("product"))
        row["product_name"] = product.display_name if product else "—"
        row["sku"] = product.sku if product else ""


def _parse_range(request):
    """Read ``start``/``end`` query params, defaulting to the last 30 days."""
    today = timezone.localdate()
    default_start = today - timedelta(days=29)

    def _parse(value, fallback):
        try:
            return date.fromisoformat(value)
        except (TypeError, ValueError):
            return fallback

    start = _parse(request.GET.get("start"), default_start)
    end = _parse(request.GET.get("end"), today)
    if start > end:
        start, end = end, start
    return start, end


class ReportsIndexView(CapabilityRequiredMixin, TemplateView):
    required_capability = Capability.VIEW_REPORTS
    template_name = "reports/index.html"


class SalesReportView(CapabilityRequiredMixin, TemplateView):
    required_capability = Capability.VIEW_REPORTS
    template_name = "reports/sales_report.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        start, end = _parse_range(self.request)

        sales = Sale.objects.filter(
            status=Sale.Status.COMPLETED,
            created_at__date__gte=start,
            created_at__date__lte=end,
        )

        totals = sales.aggregate(
            revenue=Coalesce(Sum("total"), ZERO, output_field=_money),
            tax=Coalesce(Sum("tax_total"), ZERO, output_field=_money),
            discount=Coalesce(Sum("discount_total"), ZERO, output_field=_money),
            count=Count("id"),
        )

        # Daily breakdown for the trend chart.
        daily = list(
            sales.annotate(day=TruncDate("created_at"))
            .values("day")
            .annotate(revenue=Coalesce(Sum("total"), ZERO, output_field=_money),
                      count=Count("id"))
            .order_by("day")
        )
        max_rev = max((row["revenue"] for row in daily), default=ZERO) or Decimal("1")
        for row in daily:
            # Percentage width for the CSS bar (rendered via data-width).
            row["pct"] = float(row["revenue"] / max_rev * 100)

        # Payment-method split.
        by_method = list(
            sales.values("payment_method")
            .annotate(revenue=Coalesce(Sum("total"), ZERO, output_field=_money),
                      count=Count("id"))
            .order_by("-revenue")
        )
        method_labels = dict(Sale.PaymentMethod.choices)
        for row in by_method:
            row["label"] = method_labels.get(row["payment_method"], row["payment_method"])

        ctx.update(
            start=start,
            end=end,
            totals=totals,
            daily=daily,
            by_method=by_method,
            avg_sale=(totals["revenue"] / totals["count"]) if totals["count"] else ZERO,
        )
        return ctx


class TopProductsReportView(CapabilityRequiredMixin, TemplateView):
    required_capability = Capability.VIEW_REPORTS
    template_name = "reports/top_products.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        start, end = _parse_range(self.request)

        items = (
            SaleItem.objects.filter(
                sale__status=Sale.Status.COMPLETED,
                sale__created_at__date__gte=start,
                sale__created_at__date__lte=end,
            )
            # Group by the live product so names follow the active language;
            # the stored snapshot is only a fallback.
            .values("product")
            .annotate(
                qty=Coalesce(Sum("quantity"), Decimal("0"),
                             output_field=DecimalField(max_digits=16, decimal_places=3)),
                revenue=Coalesce(Sum("line_total"), ZERO, output_field=_money),
            )
            .order_by("-revenue")[:25]
        )
        items = list(items)
        _attach_product_names(items)
        max_rev = max((row["revenue"] for row in items), default=ZERO) or Decimal("1")
        for row in items:
            row["pct"] = float(row["revenue"] / max_rev * 100)

        ctx.update(start=start, end=end, items=items)
        return ctx


class InventoryReportView(CapabilityRequiredMixin, TemplateView):
    required_capability = Capability.VIEW_REPORTS
    template_name = "reports/inventory_report.html"
    LOW_STOCK_PREVIEW = 100

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        active = Product.objects.filter(is_active=True)

        stock_value_expr = ExpressionWrapper(
            F("cost_price") * F("quantity_in_stock"), output_field=_money
        )
        retail_value_expr = ExpressionWrapper(
            F("sale_price") * F("quantity_in_stock"), output_field=_money
        )

        valuation = active.aggregate(
            cost_value=Coalesce(Sum(stock_value_expr), ZERO, output_field=_money),
            retail_value=Coalesce(Sum(retail_value_expr), ZERO, output_field=_money),
            product_count=Count("id"),
        )
        valuation["potential_margin"] = (
            valuation["retail_value"] - valuation["cost_value"]
        )

        # Only render a bounded preview of the low-stock list — with thousands
        # of products the full list would be a huge page. The count stays exact
        # and links through to the paginated, filterable product list.
        low_qs = (
            active.low_stock()
            .select_related("category")
            .order_by("quantity_in_stock", "name")
        )
        ctx.update(
            valuation=valuation,
            low_stock=low_qs[: self.LOW_STOCK_PREVIEW],
            low_stock_count=low_qs.count(),
            by_category=self._stock_by_category(active, stock_value_expr),
        )
        return ctx

    @staticmethod
    def _stock_by_category(active, stock_value_expr):
        """Stock value grouped by category, with localized category names."""
        rows = list(
            active.values("category", "category__name", "category__name_mk")
            .annotate(
                count=Count("id"),
                stock_value=Coalesce(Sum(stock_value_expr), ZERO, output_field=_money),
            )
            .order_by("-stock_value")
        )
        lang = (get_language() or "en").split("-")[0]
        for row in rows:
            translated = row.get(f"category__name_{lang}") if lang != "en" else ""
            row["category_name"] = translated or row["category__name"]
        return rows


class ProfitReportView(CapabilityRequiredMixin, TemplateView):
    required_capability = Capability.VIEW_REPORTS
    template_name = "reports/profit_report.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        start, end = _parse_range(self.request)

        # Estimated gross profit = (unit sale price - current cost) * qty.
        # Cost is the product's current cost price (a reasonable estimate for a
        # small store not tracking per-batch COGS).
        cost_expr = ExpressionWrapper(
            F("product__cost_price") * F("quantity"), output_field=_money
        )
        items = SaleItem.objects.filter(
            sale__status=Sale.Status.COMPLETED,
            sale__created_at__date__gte=start,
            sale__created_at__date__lte=end,
        )
        agg = items.aggregate(
            revenue=Coalesce(Sum("line_subtotal"), ZERO, output_field=_money),
            tax=Coalesce(Sum("line_tax"), ZERO, output_field=_money),
            cost=Coalesce(Sum(cost_expr), ZERO, output_field=_money),
        )
        agg["gross_profit"] = agg["revenue"] - agg["cost"]
        agg["margin_pct"] = (
            float(agg["gross_profit"] / agg["revenue"] * 100) if agg["revenue"] else 0.0
        )

        ctx.update(start=start, end=end, agg=agg)
        return ctx

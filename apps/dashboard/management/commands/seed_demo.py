"""Populate the database with realistic demo data for evaluation.

Usage:
    python manage.py seed_demo

Refuses to run when DEBUG is off unless ``--force`` is given, so demo accounts
(with known passwords) can never be created on a production deployment by
accident.
"""

from decimal import Decimal
import random

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.permissions import Role
from apps.inventory.models import Category, Product
from apps.inventory.services import receive_stock
from apps.purchasing.models import PurchaseOrder, PurchaseOrderItem, Supplier
from apps.purchasing.services import receive_purchase_order
from apps.sales.models import Customer
from apps.sales.services import create_sale

DEMO_PASSWORD = "MarketFlow123!"

DEMO_USERS = [
    ("owner", Role.OWNER, "Olivia", "Owner"),
    ("manager", Role.MANAGER, "Marcus", "Manager"),
    ("cashier", Role.CASHIER, "Cara", "Cashier"),
    ("stock", Role.STOCK_CLERK, "Sam", "Stocker"),
    ("accountant", Role.ACCOUNTANT, "Amina", "Accountant"),
]

# Macedonian names for the demo categories.
CATEGORY_MK = {
    "Dairy": "Млечни производи",
    "Produce": "Овошје и зеленчук",
    "Bakery": "Пекара",
    "Beverages": "Пијалоци",
    "Snacks": "Грицки",
    "Pantry": "Намирници",
    "Household": "Домаќинство",
}

PRODUCTS = [
    # (name, category, unit, cost, price, tax, reorder, macedonian_name)
    ("Whole Milk 1L", "Dairy", "each", "0.90", "1.49", "0", 20, "Полномасно млеко 1Л"),
    ("Cheddar Cheese 200g", "Dairy", "each", "2.10", "3.49", "0", 10, "Чедар сирење 200г"),
    ("Free-range Eggs (dozen)", "Dairy", "pack", "2.40", "3.99", "0", 15, "Јајца од слободен узгој (дузина)"),
    ("Bananas", "Produce", "kg", "0.80", "1.60", "0", 25, "Банани"),
    ("Tomatoes", "Produce", "kg", "1.20", "2.40", "0", 20, "Домати"),
    ("Apples", "Produce", "kg", "1.10", "2.20", "0", 20, "Јаболка"),
    ("White Bread Loaf", "Bakery", "each", "0.70", "1.30", "0", 12, "Бел леб"),
    ("Croissant", "Bakery", "each", "0.55", "1.20", "0", 10, "Кроасан"),
    ("Sparkling Water 1.5L", "Beverages", "each", "0.60", "1.10", "8.5", 30, "Газирана вода 1.5Л"),
    ("Orange Juice 1L", "Beverages", "each", "1.30", "2.60", "8.5", 15, "Портокалов сок 1Л"),
    ("Ground Coffee 500g", "Beverages", "each", "4.20", "7.50", "8.5", 8, "Мелено кафе 500г"),
    ("Potato Chips 150g", "Snacks", "each", "0.80", "1.80", "8.5", 20, "Чипс 150г"),
    ("Chocolate Bar", "Snacks", "each", "0.45", "1.10", "8.5", 40, "Чоколадо"),
    ("Spaghetti 500g", "Pantry", "each", "0.70", "1.40", "0", 18, "Шпагети 500г"),
    ("Olive Oil 750ml", "Pantry", "each", "3.80", "6.90", "0", 6, "Маслиново масло 750мл"),
    ("Canned Tomatoes 400g", "Pantry", "each", "0.60", "1.20", "0", 24, "Конзервирани домати 400г"),
    ("Dish Soap 500ml", "Household", "each", "1.10", "2.30", "8.5", 10, "Средство за миење садови 500мл"),
    ("Paper Towels (2 rolls)", "Household", "pack", "1.60", "3.20", "8.5", 12, "Хартиени крпи (2 ролни)"),
]


class Command(BaseCommand):
    help = "Create demo users, products, suppliers, purchase orders and sales."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true",
                            help="Allow seeding even when DEBUG is off.")

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError(
                "Refusing to seed demo data with DEBUG off. Re-run with --force "
                "only if you really intend to create demo accounts here."
            )

        from apps.accounts.models import User

        self.stdout.write("Creating users…")
        users = {}
        for username, role, first, last in DEMO_USERS:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "email": f"{username}@example.com",
                    "first_name": first,
                    "last_name": last,
                    "role": role,
                    "is_staff": role == Role.OWNER,
                    "is_superuser": role == Role.OWNER,
                },
            )
            if created:
                user.set_password(DEMO_PASSWORD)
                user.save()
            users[role] = user
        owner = users[Role.OWNER]
        stock_clerk = users[Role.STOCK_CLERK]
        cashier = users[Role.CASHIER]

        self.stdout.write("Creating categories & products…")
        categories = {}
        for row in PRODUCTS:
            cat_name = row[1]
            if cat_name not in categories:
                cat_obj = Category.objects.get_or_create(
                    name=cat_name,
                    defaults={"name_mk": CATEGORY_MK.get(cat_name, "")},
                )[0]
                # Backfill the translation on pre-existing rows.
                if not cat_obj.name_mk and CATEGORY_MK.get(cat_name):
                    cat_obj.name_mk = CATEGORY_MK[cat_name]
                    cat_obj.save(update_fields=["name_mk"])
                categories[cat_name] = cat_obj

        products = []
        for i, (name, cat, unit, cost, price, tax, reorder, name_mk) in enumerate(
            PRODUCTS, start=1
        ):
            product, created = Product.objects.get_or_create(
                sku=f"SKU{i:04d}",
                defaults={
                    "name": name,
                    "name_mk": name_mk,
                    "category": categories[cat],
                    "unit": unit,
                    "cost_price": Decimal(cost),
                    "sale_price": Decimal(price),
                    "tax_rate": Decimal(tax),
                    "reorder_level": Decimal(reorder),
                    "barcode": f"20000000{i:05d}",
                    "created_by": owner,
                },
            )
            if not created and not product.name_mk:
                product.name_mk = name_mk
                product.save(update_fields=["name_mk"])
            products.append(product)

        self.stdout.write("Creating suppliers…")
        suppliers = []
        for sname in ["FreshFarm Distributors", "DailyGoods Wholesale", "BevCo Supplies"]:
            suppliers.append(Supplier.objects.get_or_create(
                name=sname,
                defaults={"contact_person": "Sales Desk", "email": f"orders@{sname.split()[0].lower()}.example",
                          "phone": "+1 555 0100"},
            )[0])

        self.stdout.write("Stocking up via purchase orders…")
        # Split products across suppliers and receive a PO to load initial stock.
        for idx, supplier in enumerate(suppliers):
            po = PurchaseOrder.objects.create(
                supplier=supplier, created_by=stock_clerk,
                status=PurchaseOrder.Status.DRAFT,
            )
            group = products[idx::len(suppliers)]
            for product in group:
                PurchaseOrderItem.objects.create(
                    purchase_order=po, product=product,
                    quantity=Decimal(random.randint(40, 120)),
                    unit_cost=product.cost_price,
                )
            po.recalculate_totals()
            if po.status != PurchaseOrder.Status.RECEIVED:
                receive_purchase_order(po, user=stock_clerk)

        self.stdout.write("Creating customers…")
        customers = []
        for cname in ["Corner Café", "Nadia Rossi", "Green Grocer Ltd"]:
            customers.append(Customer.objects.get_or_create(
                name=cname, defaults={"email": f"{cname.split()[0].lower()}@example.com"},
            )[0])

        self.stdout.write("Recording demo sales…")
        # Re-query so stock levels reflect the received purchase orders.
        active_products = list(Product.objects.filter(quantity_in_stock__gt=5))
        for _ in range(25):
            lines = []
            sample_size = min(random.randint(1, 5), len(active_products))
            for product in random.sample(active_products, sample_size):
                lines.append({"product_id": product.pk, "quantity": random.randint(1, 4)})
            try:
                create_sale(
                    cashier=cashier,
                    lines=lines,
                    payment_method=random.choice(["cash", "card", "mobile"]),
                    amount_tendered=Decimal("1000.00"),
                    customer=random.choice(customers + [None, None]),
                )
            except Exception as exc:  # pragma: no cover - defensive for demo
                self.stderr.write(f"  skipped a sale: {exc}")

        self.stdout.write(self.style.SUCCESS("\nDemo data ready!"))
        self.stdout.write("Log in with any of these accounts (password: "
                          f"{DEMO_PASSWORD}):")
        for username, role, *_ in DEMO_USERS:
            self.stdout.write(f"  • {username:11s} — {dict(Role.CHOICES)[role]}")

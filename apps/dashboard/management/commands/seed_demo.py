"""Populate the database with realistic demo data for evaluation.

Usage:
    python manage.py seed_demo

Refuses to run when DEBUG is off unless ``--force`` is given, so demo accounts
(with known passwords) can never be created on a production deployment by
accident.

Every user-facing field is filled in with meaningful, consistent data — in
both English and Macedonian where the model carries a translated column — so
the demo store looks complete in either language. Re-running the command
backfills any values that were left empty by an earlier seed.
"""

from datetime import timedelta
from decimal import Decimal
import random

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.permissions import Role
from apps.inventory.models import Category, Product
from apps.purchasing.models import PurchaseOrder, PurchaseOrderItem, Supplier
from apps.purchasing.services import receive_purchase_order
from apps.sales.models import Customer
from apps.sales.services import create_sale

DEMO_PASSWORD = "MarketFlow123!"

# (username, role, first name, last name, phone)
DEMO_USERS = [
    ("owner", Role.OWNER, "Olivia", "Owner", "+389 70 100 200"),
    ("manager", Role.MANAGER, "Marcus", "Manager", "+389 70 100 201"),
    ("cashier", Role.CASHIER, "Cara", "Cashier", "+389 70 100 202"),
    ("stock", Role.STOCK_CLERK, "Sam", "Stocker", "+389 70 100 203"),
    ("accountant", Role.ACCOUNTANT, "Amina", "Accountant", "+389 70 100 204"),
]

# Macedonian names and descriptions for the demo categories.
# name -> (name_mk, description_en, description_mk)
CATEGORIES = {
    "Dairy": (
        "Млечни производи",
        "Milk, cheese, eggs and other chilled dairy products.",
        "Млеко, сирење, јајца и други разладени млечни производи.",
    ),
    "Produce": (
        "Овошје и зеленчук",
        "Fresh fruit and vegetables, delivered daily.",
        "Свежо овошје и зеленчук, со дневна испорака.",
    ),
    "Bakery": (
        "Пекара",
        "Freshly baked bread, pastries and rolls.",
        "Свежо печен леб, печива и лепчиња.",
    ),
    "Beverages": (
        "Пијалоци",
        "Water, juices, coffee and other soft drinks.",
        "Вода, сокови, кафе и други безалкохолни пијалоци.",
    ),
    "Snacks": (
        "Грицки",
        "Chips, chocolate and sweet or savoury treats.",
        "Чипс, чоколадо и слатки или солени грицки.",
    ),
    "Pantry": (
        "Намирници",
        "Dry goods, pasta, oils and canned staples.",
        "Суви производи, тестенини, масла и конзервирани намирници.",
    ),
    "Household": (
        "Домаќинство",
        "Cleaning supplies and everyday home essentials.",
        "Средства за чистење и секојдневни потрепштини за домот.",
    ),
}

# (name, category, unit, cost, price, tax, reorder, name_mk, description_en, description_mk)
PRODUCTS = [
    ("Whole Milk 1L", "Dairy", "each", "0.90", "1.49", "0", 20, "Полномасно млеко 1Л",
     "Fresh full-fat cow's milk, pasteurised and homogenised. Ideal for drinking, coffee and cooking.",
     "Свежо полномасно кравјо млеко, пастеризирано и хомогенизирано. Идеално за пиење, кафе и готвење."),
    ("Cheddar Cheese 200g", "Dairy", "each", "2.10", "3.49", "0", 10, "Чедар сирење 200г",
     "Matured cheddar with a rich, tangy flavour. Perfect for sandwiches, grating and cheese boards.",
     "Зреано чедар сирење со богат, пикантен вкус. Совршено за сендвичи, рендање и сирни плата."),
    ("Free-range Eggs (dozen)", "Dairy", "pack", "2.40", "3.99", "0", 15, "Јајца од слободен узгој (дузина)",
     "A dozen large free-range eggs from cage-free hens. Great for baking and breakfast.",
     "Дузина големи јајца од кокошки одгледувани на слобода, без кафези. Одлични за печиво и појадок."),
    ("Bananas", "Produce", "kg", "0.80", "1.60", "0", 25, "Банани",
     "Sweet, ripe bananas sold by the kilogram. A quick, potassium-rich snack for the whole family.",
     "Слатки, зрели банани на килограм. Брза грицка богата со калиум за целото семејство."),
    ("Tomatoes", "Produce", "kg", "1.20", "2.40", "0", 20, "Домати",
     "Vine-ripened tomatoes, juicy and full of flavour. Ideal for salads, sauces and sandwiches.",
     "Домати зреани на лоза, сочни и полни со вкус. Идеални за салати, сосови и сендвичи."),
    ("Apples", "Produce", "kg", "1.10", "2.20", "0", 20, "Јаболка",
     "Crisp, sweet apples sold by the kilogram. A healthy snack and a baking favourite.",
     "Крцкави, слатки јаболка на килограм. Здрава грицка и омилен избор за печиво."),
    ("White Bread Loaf", "Bakery", "each", "0.70", "1.30", "0", 12, "Бел леб",
     "Freshly baked white loaf with a soft crumb and golden crust. Baked daily in-store.",
     "Свежо испечен бел леб со мека средина и златна кора. Се пече секој ден во продавницата."),
    ("Croissant", "Bakery", "each", "0.55", "1.20", "0", 10, "Кроасан",
     "Buttery, flaky French-style croissant. Best enjoyed warm with a morning coffee.",
     "Путерест, ливчест кроасан на француски начин. Најдобар топол со утринско кафе."),
    ("Sparkling Water 1.5L", "Beverages", "each", "0.60", "1.10", "8.5", 30, "Газирана вода 1.5Л",
     "Refreshing carbonated spring water in a 1.5L bottle. Lightly sparkling and calorie-free.",
     "Освежувачка газирана изворска вода во шише од 1.5Л. Благо газирана и без калории."),
    ("Orange Juice 1L", "Beverages", "each", "1.30", "2.60", "8.5", 15, "Портокалов сок 1Л",
     "100% orange juice with no added sugar. A vitamin C-rich start to the morning.",
     "100% портокалов сок без додаден шеќер. Богат со витамин Ц за добар почеток на денот."),
    ("Ground Coffee 500g", "Beverages", "each", "4.20", "7.50", "8.5", 8, "Мелено кафе 500г",
     "Medium-roast ground coffee with a smooth, aromatic finish. Suitable for filter and moka pots.",
     "Средно печено мелено кафе со мек, ароматичен вкус. Погодно за филтер и моко апарати."),
    ("Potato Chips 150g", "Snacks", "each", "0.80", "1.80", "8.5", 20, "Чипс 150г",
     "Crunchy salted potato chips in a 150g bag. The classic snack for sharing.",
     "Крцкав солен чипс од компир во пакување од 150г. Класична грицка за споделување."),
    ("Chocolate Bar", "Snacks", "each", "0.45", "1.10", "8.5", 40, "Чоколадо",
     "Smooth milk chocolate bar. A sweet treat for any time of day.",
     "Мазна млечна чоколада. Слатко задоволство за секое време од денот."),
    ("Spaghetti 500g", "Pantry", "each", "0.70", "1.40", "0", 18, "Шпагети 500г",
     "Durum-wheat spaghetti that cooks al dente in minutes. A pantry staple for quick meals.",
     "Шпагети од тврда пченица што се готват ал денте за неколку минути. Основна намирница за брзи оброци."),
    ("Olive Oil 750ml", "Pantry", "each", "3.80", "6.90", "0", 6, "Маслиново масло 750мл",
     "Extra-virgin olive oil, cold-pressed for a fruity aroma. Ideal for dressings and cooking.",
     "Екстра девствено маслиново масло, ладно цедено за овошна арома. Идеално за преливи и готвење."),
    ("Canned Tomatoes 400g", "Pantry", "each", "0.60", "1.20", "0", 24, "Конзервирани домати 400г",
     "Peeled plum tomatoes in juice, ready for sauces, soups and stews. Long shelf life.",
     "Излупени домати во сок, готови за сосови, супи и чорби. Долг рок на траење."),
    ("Dish Soap 500ml", "Household", "each", "1.10", "2.30", "8.5", 10, "Средство за миење садови 500мл",
     "Concentrated washing-up liquid that cuts through grease. Gentle on hands, tough on dishes.",
     "Концентрирано средство за миење садови што ја отстранува маснотијата. Нежно за рацете, ефикасно на садовите."),
    ("Paper Towels (2 rolls)", "Household", "pack", "1.60", "3.20", "8.5", 12, "Хартиени крпи (2 ролни)",
     "Absorbent two-ply kitchen paper towels, pack of two rolls. Strong even when wet.",
     "Впивливи двослојни кујнски хартиени крпи, пакување од две ролни. Издржливи и кога се влажни."),
]

# name -> dict of the remaining supplier fields.
SUPPLIERS = {
    "FreshFarm Distributors": {
        "contact_person": "Ana Petrovska",
        "email": "orders@freshfarm.example",
        "phone": "+389 2 3091 100",
        "address": "Ул. Партизанска бр. 45\n1000 Скопје",
        "tax_id": "MK4030999123456",
        "notes": ("Delivers fresh produce and dairy every weekday morning. "
                  "/ Испорачува свежо овошје, зеленчук и млечни производи секое работно утро."),
    },
    "DailyGoods Wholesale": {
        "contact_person": "Bojan Stojanov",
        "email": "orders@dailygoods.example",
        "phone": "+389 2 3244 200",
        "address": "Бул. Илинден бр. 108\n1000 Скопје",
        "tax_id": "MK4030999234567",
        "notes": ("Wholesale supplier for pantry and household goods; net-30 payment terms. "
                  "/ Големопродажен добавувач за намирници и производи за домаќинство; рок на плаќање 30 дена."),
    },
    "BevCo Supplies": {
        "contact_person": "Ivana Nikolik",
        "email": "orders@bevco.example",
        "phone": "+389 2 2670 300",
        "address": "Ул. 1520 бр. 12\n1060 Скопје",
        "tax_id": "MK4030999345678",
        "notes": ("Specialises in beverages and bottled water; minimum order of ten cases. "
                  "/ Специјализиран за пијалоци и флаширана вода; минимална нарачка од десет пакувања."),
    },
}

# name -> dict of the remaining customer fields.
CUSTOMERS = {
    "Corner Café": {
        "email": "corner@example.com",
        "phone": "+389 2 3117 450",
        "address": "Ул. Македонија бр. 22\n1000 Скопје",
        "tax_id": "MK4080012556789",
        "notes": ("Regular wholesale account; orders coffee and pastries weekly. "
                  "/ Редовен големопродажен клиент; нарачува кафе и печива секоја недела."),
    },
    "Nadia Rossi": {
        "email": "nadia@example.com",
        "phone": "+389 70 234 118",
        "address": "Ул. Никола Вапцаров бр. 8/3\n1000 Скопје",
        "tax_id": "MK1008962440021",
        "notes": ("Loyalty member since 2023; prefers to be contacted by phone. "
                  "/ Член на програмата за лојалност од 2023; претпочита контакт по телефон."),
    },
    "Green Grocer Ltd": {
        "email": "green@example.com",
        "phone": "+389 2 3086 900",
        "address": "Бул. АСНОМ бр. 70\n1000 Скопје",
        "tax_id": "MK4080015667890",
        "notes": ("Buys fresh produce in bulk for resale; net-15 payment terms. "
                  "/ Купува свежо овошје и зеленчук на големо за препродажба; рок на плаќање 15 дена."),
    },
}


def _backfill(instance, values):
    """Set each field in ``values`` only where the instance's value is empty,
    then save just the changed columns. Returns the list of updated fields.

    This keeps re-runs idempotent while still filling gaps left by an earlier
    seed, and never clobbers data a demo user may have edited by hand.
    """
    changed = []
    for field, value in values.items():
        if not getattr(instance, field) and value:
            setattr(instance, field, value)
            changed.append(field)
    if changed:
        instance.save(update_fields=changed)
    return changed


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
        for username, role, first, last, phone in DEMO_USERS:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "email": f"{username}@example.com",
                    "first_name": first,
                    "last_name": last,
                    "role": role,
                    "phone": phone,
                    "is_staff": role == Role.OWNER,
                    "is_superuser": role == Role.OWNER,
                },
            )
            if created:
                user.set_password(DEMO_PASSWORD)
                user.save()
            else:
                _backfill(user, {"phone": phone, "first_name": first, "last_name": last})
            users[role] = user
        owner = users[Role.OWNER]
        stock_clerk = users[Role.STOCK_CLERK]
        cashier = users[Role.CASHIER]

        self.stdout.write("Creating categories & products…")
        categories = {}
        for cat_name, (name_mk, desc_en, desc_mk) in CATEGORIES.items():
            cat_obj, _created = Category.objects.get_or_create(
                name=cat_name,
                defaults={
                    "name_mk": name_mk,
                    "description": desc_en,
                    "description_mk": desc_mk,
                },
            )
            # Backfill translations / descriptions on pre-existing rows.
            _backfill(cat_obj, {
                "name_mk": name_mk,
                "description": desc_en,
                "description_mk": desc_mk,
            })
            categories[cat_name] = cat_obj

        products = []
        for i, (name, cat, unit, cost, price, tax, reorder, name_mk, desc_en, desc_mk) in enumerate(
            PRODUCTS, start=1
        ):
            product, created = Product.objects.get_or_create(
                sku=f"SKU{i:04d}",
                defaults={
                    "name": name,
                    "name_mk": name_mk,
                    "description": desc_en,
                    "description_mk": desc_mk,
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
            if not created:
                _backfill(product, {
                    "name_mk": name_mk,
                    "description": desc_en,
                    "description_mk": desc_mk,
                })
            products.append(product)

        self.stdout.write("Creating suppliers…")
        suppliers = []
        for sname, fields in SUPPLIERS.items():
            supplier, created = Supplier.objects.get_or_create(
                name=sname, defaults=fields,
            )
            if not created:
                _backfill(supplier, fields)
            suppliers.append(supplier)

        self.stdout.write("Stocking up via purchase orders…")
        # Split products across suppliers and receive a PO to load initial stock.
        today = timezone.localdate()
        for idx, supplier in enumerate(suppliers):
            po = PurchaseOrder.objects.create(
                supplier=supplier, created_by=stock_clerk,
                status=PurchaseOrder.Status.DRAFT,
                expected_date=today + timedelta(days=3 + idx),
                notes=(f"Opening stock order for {supplier.name}. "
                       f"/ Почетна нарачка за отворање на залихата од {supplier.name}."),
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
        for cname, fields in CUSTOMERS.items():
            customer, created = Customer.objects.get_or_create(
                name=cname, defaults=fields,
            )
            if not created:
                _backfill(customer, fields)
            customers.append(customer)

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

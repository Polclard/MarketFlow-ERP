"""Add store loyalty cards and points to customers and sales.

Every customer gets a unique store-card number and a points balance; sales
record the points redeemed and earned. The card number is populated in three
steps so the change is safe on a database that already holds customers: add the
column blank, backfill a unique number for each existing row, then enforce the
unique constraint and the runtime default.
"""

import secrets

import apps.sales.models
from django.db import migrations, models


def issue_card_numbers(apps, schema_editor):
    """Give every pre-existing customer a unique store-card number."""
    Customer = apps.get_model("sales", "Customer")
    used = set(
        Customer.objects.exclude(card_number="").values_list("card_number", flat=True)
    )
    for customer in Customer.objects.filter(card_number="").iterator():
        while True:
            candidate = "2" + "".join(secrets.choice("0123456789") for _ in range(12))
            if candidate not in used:
                used.add(candidate)
                break
        Customer.objects.filter(pk=customer.pk).update(card_number=candidate)


class Migration(migrations.Migration):

    dependencies = [
        ("sales", "0001_initial"),
    ]

    operations = [
        # 1. Add the column blank so every existing row can share the default
        #    while we populate it (a blank string can't satisfy `unique`).
        migrations.AddField(
            model_name="customer",
            name="card_number",
            field=models.CharField(
                blank=True,
                default="",
                editable=False,
                help_text="Auto-issued store-card number.",
                max_length=32,
            ),
        ),
        # 2. Backfill a unique card number for any customer that predates this.
        migrations.RunPython(issue_card_numbers, migrations.RunPython.noop),
        # 3. Enforce uniqueness and switch to the runtime default that numbers
        #    each new customer on creation.
        migrations.AlterField(
            model_name="customer",
            name="card_number",
            field=models.CharField(
                default=apps.sales.models.generate_card_number,
                editable=False,
                help_text="Auto-issued store-card number.",
                max_length=32,
                unique=True,
            ),
        ),
        migrations.AddField(
            model_name="customer",
            name="loyalty_points",
            field=models.PositiveIntegerField(
                default=0, help_text="Store-card points. 1 point = 1 денар of value."
            ),
        ),
        migrations.AddField(
            model_name="sale",
            name="points_earned",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="sale",
            name="points_redeemed",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AlterField(
            model_name="payment",
            name="method",
            field=models.CharField(
                choices=[
                    ("cash", "Cash"),
                    ("card", "Card"),
                    ("mobile", "Mobile / wallet"),
                    ("credit", "Store credit (pay later)"),
                    ("points", "Store card points"),
                ],
                default="cash",
                max_length=10,
            ),
        ),
        migrations.AlterField(
            model_name="sale",
            name="payment_method",
            field=models.CharField(
                choices=[
                    ("cash", "Cash"),
                    ("card", "Card"),
                    ("mobile", "Mobile / wallet"),
                    ("credit", "Store credit (pay later)"),
                    ("points", "Store card points"),
                ],
                default="cash",
                max_length=10,
            ),
        ),
    ]

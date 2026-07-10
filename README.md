# MarketFlow ERP

A complete, security-first **Retail Management System** for supermarkets,
grocery stores and local markets — built with Django. A store owner can run
every part of the business from one dashboard: point of sale, inventory,
suppliers, purchasing, invoicing, customers, reporting and staff management —
with multiple employees working at the same time.

Think Loyverse / Square / Odoo, scoped down to what a single independent store
actually needs, and hardened for real-world use.

---

## Features

| Area | What you get |
|------|--------------|
| **Authentication** | Custom user model, Argon2 password hashing, strong password policy, brute-force lockout (django-axes), 8-hour sessions |
| **Role-based access** | 5 roles (Owner, Manager, Cashier, Stock clerk, Accountant) mapped to fine-grained *capabilities*; the UI and the backend both enforce them |
| **Point of Sale** | Fast product search / barcode lookup, live cart, tax & discount handling, cash/card/mobile/credit payments, change calculation, printable receipt |
| **Loyalty store card** | Every registered customer gets a scannable store-card number and a points balance; points are earned on spend at a configurable, profit-safe rate (1 point = 1 ден) and can be redeemed at the POS — in full or alongside cash — with the balance shown on the customer's tab |
| **Inventory** | Products, categories, SKUs & barcodes, per-unit pricing & tax, stock levels, low-stock alerts, manual stock adjustments, full stock-movement ledger |
| **Suppliers & purchasing** | Supplier directory, purchase orders with line items, "receive into stock" that updates inventory and cost prices atomically |
| **Sales & invoicing** | Sales history, void-with-restock, invoices, partial/credit payments, customer accounts |
| **Reports & analytics** | Sales trends, top products, inventory valuation, estimated gross profit — all from live aggregate queries |
| **Auditing** | Tamper-evident audit log of logins, user changes, stock adjustments, sales, voids, payments and PO receipts |
| **Concurrency-safe** | Stock changes and checkouts run in DB transactions with row locking so simultaneous cashiers can't oversell or corrupt stock |
| **Bilingual (EN / MK)** | Full English + **Macedonian** interface with a per-user language switch, denar (ден) currency formatting, and translated product/category data. Translations are authored as an **XLIFF** catalog |

---

## Tech stack

- **Django 5.1** (LTS-track), Python 3.11+
- **SQLite** by default; **PostgreSQL** in production (via `DATABASE_URL`)
- **argon2-cffi** — password hashing
- **django-axes** — login brute-force protection
- **WhiteNoise** — compressed, hashed static file serving
- **django-environ** — 12-factor configuration
- No front-end build step and **no external CDNs** — all CSS/JS is self-hosted so the app runs under a strict Content-Security-Policy.

---

## Quick start

```bash
# 1. Clone and enter the project
cd MarketFlow-ERP

# 2. Create a virtualenv and install dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Configure the environment
cp .env.example .env
# For development the defaults work as-is (DEBUG=True).
# Generate a secret key for anything beyond local play:
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"

# 4. Set up the database
python manage.py migrate

# 5. (Optional) Load demo data — users, products, suppliers, sales
python manage.py seed_demo

# 6. Run it
python manage.py runserver
```

Open <http://127.0.0.1:8000/>.

### Demo accounts

After `seed_demo`, log in with any of these (password: **`MarketFlow123!`**):

| Username | Role | Can do |
|----------|------|--------|
| `owner` | Owner / Administrator | Everything, incl. user management & audit log |
| `manager` | Store manager | Inventory, purchasing, sales, invoices, reports |
| `cashier` | Cashier | POS, sales, invoices, customers |
| `stock` | Stock clerk | Inventory & purchasing |
| `accountant` | Accountant | Invoices, payments, reports |

> The demo seeder refuses to run when `DEBUG=False` unless you pass `--force`,
> so demo passwords can never land on a production box by accident.

To create your own admin instead:

```bash
python manage.py createsuperuser
```

---

## Running the tests

```bash
python manage.py test
```

41 tests cover the security-critical and business-critical paths: RBAC
enforcement (403/redirect), Argon2 hashing, auth auditing, security headers,
stock oversell prevention, atomic checkout & rollback, server-side pricing,
void-with-restock, purchase-order receiving, and invoice payments.

---

## Project structure

```
config/                 Django project (settings, urls, wsgi/asgi)
apps/
  accounts/             Custom user, RBAC, auth, audit log, CSP middleware
  inventory/            Categories, products, stock-movement service
  purchasing/           Suppliers, purchase orders, receiving service
  sales/                Customers, POS checkout service, sales, invoices, payments
  reports/              Analytics views (aggregations)
  dashboard/            Home dashboard, context processors, template tags, seed_demo
templates/              Server-rendered templates (base + per-app)
static/                 Self-hosted CSS & JS (no CDNs)
```

Business logic lives in each app's `services.py` (e.g. `sales/services.create_sale`,
`inventory/services.apply_stock_movement`) so the transactional, security-sensitive
code is in one reviewable place rather than scattered through views.

---

## Security

Security is a first-class concern here — see **[SECURITY.md](SECURITY.md)** for
the full rundown. Highlights:

- Secrets and environment come from `.env` / environment variables, never code.
- `python manage.py check --deploy` passes cleanly with production settings.
- Argon2 hashing, 10-char minimum passwords with Django's validators.
- Brute-force lockout on repeated failed logins.
- Strict, nonce-based **Content-Security-Policy**, `X-Frame-Options: DENY`,
  nosniff, referrer policy, secure/HttpOnly/SameSite cookies.
- HTTPS enforcement + HSTS auto-enabled when `DEBUG=False`.
- Authorization enforced server-side on every view via capability checks.
- ORM everywhere (no raw SQL) → SQL-injection safe; templates auto-escape → XSS safe.
- Money handled with `Decimal`; **prices are always recomputed on the server**,
  so a tampered POS request cannot change what an item costs.
- Financial records (sales, invoices, audit log) are void-only / append-only,
  never deletable through the app.

---

## Localization (English / Macedonian)

The interface ships in **English** and **Macedonian (Македонски)**. Employees
switch language from the `EN | MK` toggle in the top bar (also on the login
screen); the choice is stored per user. When Macedonian is active, money is
formatted as the **denar** (e.g. `1.234,50 ден`) and product/category names show
their Macedonian values.

Translations are maintained as a standards-compliant **XLIFF 1.2** file at
`locale/mk/LC_MESSAGES/django.xlf`, generated from the canonical catalog in
`config/translations_mk.py`. The pipeline needs no gettext binaries:

```bash
# 1. (Re)generate the XLIFF from the canonical translations
python manage.py make_xliff

# 2. Compile the XLIFF into the .po (reference) and .mo (runtime) catalogs
python manage.py compile_xliff
```

`compile_xliff` writes the binary `.mo` that Django loads at runtime, so after
editing translations (either `config/translations_mk.py` then `make_xliff`, or
the `.xlf` directly) just re-run `compile_xliff`. Product data is translated via
`name_mk` / `description_mk` fields, shown automatically based on the active
language.

To add another language, add `("<code>", _("Name"))` to `LANGUAGES`, create a
`locale/<code>/LC_MESSAGES/django.xlf`, add a `name_<code>` display path if you
want translated product data, and run `compile_xliff --locale <code>`.

## Production deployment

1. Set real environment variables (see `.env.example`):
   ```
   DJANGO_DEBUG=False
   DJANGO_SECRET_KEY=<50+ random chars>
   DJANGO_ALLOWED_HOSTS=erp.yourstore.com
   DJANGO_CSRF_TRUSTED_ORIGINS=https://erp.yourstore.com
   DJANGO_SECURE_SSL_REDIRECT=True
   DJANGO_HSTS_SECONDS=31536000
   DATABASE_URL=postgres://user:pass@host:5432/marketflow
   ```
2. `pip install -r requirements.txt` (uncomment the `psycopg` line for Postgres).
3. `python manage.py migrate`
4. `python manage.py compile_xliff` (builds the Macedonian `.mo` catalog)
5. `python manage.py collectstatic --noinput`
6. Serve with a production WSGI/ASGI server (gunicorn/uvicorn) behind a TLS
   terminating reverse proxy. `SECURE_PROXY_SSL_HEADER` is already configured for
   the common `X-Forwarded-Proto` setup.

---

## License

Provided as-is for evaluation and further development.

# Security overview — MarketFlow ERP

This document describes the security controls built into MarketFlow ERP and how
to operate it safely. The application is designed to pass
`python manage.py check --deploy` with **zero warnings** under production
settings.

## Configuration & secrets

- All secrets and environment-specific settings are read from environment
  variables / a local `.env` file via **django-environ**. Nothing sensitive is
  committed to source control; `.env` is git-ignored and only `.env.example`
  (with placeholders) is tracked.
- `SECRET_KEY` has no usable default when `DEBUG=False` — the app refuses to
  start in production without a real secret.
- `DEBUG` defaults to **False**. It must be explicitly enabled for development.
- `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` are environment-driven.

## Authentication

- **Custom user model** (`accounts.User`) from the start (Django best practice).
- **Argon2** password hashing (`argon2-cffi`), the strongest hasher Django ships
  with, ahead of PBKDF2/bcrypt fallbacks for verifying legacy hashes.
- Password validators: minimum length 10, user-attribute similarity, common-password
  and numeric-only rejection.
- **django-axes** locks out an IP + username after 5 failed attempts (configurable)
  with a cooling-off period, mitigating brute-force and credential-stuffing.
- Sessions expire after an 8-hour shift; cookies are `HttpOnly` + `SameSite=Lax`,
  and `Secure` in production.
- Every login, logout and failed login is written to the audit trail.

## Authorization (RBAC)

- Access is modelled as explicit **capabilities** (e.g. `process_sales`,
  `manage_users`, `view_reports`) mapped to five roles.
- Enforcement is **server-side** on every protected view through
  `CapabilityRequiredMixin` / `capability_required` — the navigation only *hides*
  what you can't do; the backend *rejects* it regardless.
- Unauthenticated users are redirected to login; authenticated-but-unauthorized
  users get a hard **403** (no silent redirects that mask missing permissions).
- Users cannot deactivate or demote their own Owner account.

## Web-layer hardening

- **Content-Security-Policy**: strict, per-request **nonce-based** policy —
  `default-src 'self'`, no inline/remote scripts, `object-src 'none'`,
  `frame-ancestors 'none'`, `base-uri 'self'`, `form-action 'self'`. All CSS/JS
  is self-hosted (no CDNs), so the policy needs no `unsafe-inline`. The Django
  admin gets a slightly relaxed style policy scoped only to `/admin/`.
- `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: same-origin`, `Cross-Origin-Opener-Policy: same-origin`.
- **CSRF** protection on all state-changing requests (Django middleware +
  `{% csrf_token %}` on every form, including logout).
- **HTTPS**: when `DEBUG=False`, `SECURE_SSL_REDIRECT`, `Secure` cookies and
  **HSTS** (with `includeSubDomains` + `preload`) are enabled.
- Upload size caps (`DATA_UPLOAD_MAX_MEMORY_SIZE`, field-count limit) blunt
  memory-exhaustion DoS.

## Application-layer safety

- **No raw SQL** — the Django ORM is used throughout, eliminating SQL injection.
- **Auto-escaping templates** — output is HTML-escaped by default, preventing XSS.
- **Server-authoritative pricing** — the POS only sends `{product_id, quantity}`;
  all prices, taxes and totals are recomputed from the database at checkout, so a
  tampered request cannot alter prices.
- **Money as `Decimal`** with explicit 2-dp rounding — no float rounding errors.
- **Atomicity & locking** — checkout, stock movements, PO receipt and voids run in
  `transaction.atomic` blocks with `select_for_update` row locks. Concurrent
  cashiers cannot oversell or corrupt stock, and a failure rolls back the whole
  operation (no half-finished sales).
- **Tamper-evident records** — the audit log is append-only; sales and invoices are
  void-only. None can be edited or deleted through the app or the admin.

## Auditing

The `accounts.AuditLog` model records the actor, action, target, detail, client IP
and timestamp for security- and money-sensitive events: logins (success/failure),
user create/update, password changes, stock adjustments, completed sales, voids,
payments and purchase-order receipts. Entries are read-only in the admin.

## Reporting a concern

This is an evaluation project. In a real deployment, route security reports to a
monitored address and keep dependencies patched (`pip list --outdated`), since the
pinned versions in `requirements.txt` will need periodic security updates.

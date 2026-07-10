"""
Django settings for MarketFlow ERP.

Security-first configuration. Every secret and every environment-specific
toggle is read from the environment (see ``.env.example``) so that no
credentials live in source control. Sensible, safe production defaults are
applied automatically whenever ``DJANGO_DEBUG`` is off.
"""

import os
import sys
from pathlib import Path

import environ

# True while running the test suite; used to relax a few production-only knobs.
TESTING = "test" in sys.argv

BASE_DIR = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# Environment
# ---------------------------------------------------------------------------
env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DJANGO_ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    DJANGO_CSRF_TRUSTED_ORIGINS=(list, []),
    DJANGO_SECURE_SSL_REDIRECT=(bool, False),
    DJANGO_HSTS_SECONDS=(int, 0),
    AXES_FAILURE_LIMIT=(int, 5),
    AXES_COOLOFF_HOURS=(int, 1),
    STORE_NAME=(str, "MarketFlow Market"),
    STORE_CURRENCY=(str, "USD"),
    STORE_CURRENCY_SYMBOL=(str, "$"),
    STORE_DEFAULT_TAX_RATE=(str, "0"),
    LOYALTY_POINTS_EARN_PERCENT=(str, "1"),
)

# Read a local .env file if present (never committed).
environ.Env.read_env(BASE_DIR / ".env")

DEBUG = env("DJANGO_DEBUG")

# True while running inside Vercel's build image or serverless runtime — Vercel
# injects ``VERCEL=1`` in both. We use it to apply serverless-safe defaults:
# an external Postgres database, no long-lived DB connections, and trusting the
# platform-assigned ``*.vercel.app`` hostnames.
ON_VERCEL = bool(os.environ.get("VERCEL"))

# The secret key must always be provided. In development we fall back to an
# obviously-insecure value; in production a real secret is mandatory.
SECRET_KEY = env(
    "DJANGO_SECRET_KEY",
    default="dev-insecure-key-change-me" if DEBUG else environ.Env.NOTSET,
)

ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env("DJANGO_CSRF_TRUSTED_ORIGINS")

# On Vercel the public hostname is assigned per deployment (and per branch for
# preview deployments), so we trust the platform-provided hostnames instead of
# hard-coding them. This means DJANGO_ALLOWED_HOSTS does not need to be set for a
# normal *.vercel.app deployment, and CSRF POSTs (e.g. login) work out of the box.
if ON_VERCEL:
    _vercel_hosts = [
        h
        for h in (
            os.environ.get("VERCEL_URL"),
            os.environ.get("VERCEL_BRANCH_URL"),
            os.environ.get("VERCEL_PROJECT_PRODUCTION_URL"),
        )
        if h
    ]
    ALLOWED_HOSTS = list(ALLOWED_HOSTS) + [".vercel.app", *_vercel_hosts]
    CSRF_TRUSTED_ORIGINS = list(CSRF_TRUSTED_ORIGINS) + [
        "https://*.vercel.app",
        *(f"https://{h}" for h in _vercel_hosts),
    ]

# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.humanize",
    "django.contrib.staticfiles",
]
THIRD_PARTY_APPS = [
    "axes",  # brute-force protection
]

LOCAL_APPS = [
    "apps.accounts",
    "apps.inventory",
    "apps.purchasing",
    "apps.sales",
    "apps.reports",
    "apps.dashboard",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# ---------------------------------------------------------------------------
# Middleware  (order matters)
# ---------------------------------------------------------------------------
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    # LocaleMiddleware activates the user's chosen language (session/cookie).
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.accounts.middleware.ContentSecurityPolicyMiddleware",
    # Axes must be last so it sees the fully-authenticated request.
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.i18n",
                "apps.dashboard.context_processors.store_settings",
                "apps.accounts.context_processors.navigation",
            ],
        },
    },
]
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
# Vercel's Postgres / Neon integration exposes the connection string under one
# of a couple of names depending on how it was added. Normalize to DATABASE_URL
# so the same code path serves local SQLite and production Postgres.
for _pg_var in ("DATABASE_URL", "POSTGRES_URL"):
    if os.environ.get(_pg_var):
        os.environ.setdefault("DATABASE_URL", os.environ[_pg_var])
        break

DATABASES = {
    "default": env.db_url(
        "DATABASE_URL",
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
    ),
}
# Serverless functions are short-lived and reach Postgres through a transaction
# pooler (pgBouncer), so persistent connections and server-side cursors must be
# disabled on Vercel. A small CONN_MAX_AGE still helps a long-running local or
# VM deployment survive concurrent employee traffic.
DATABASES["default"]["CONN_MAX_AGE"] = env.int(
    "DB_CONN_MAX_AGE", default=0 if ON_VERCEL else 60
)
if ON_VERCEL:
    DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Authentication & authorization
# ---------------------------------------------------------------------------
AUTH_USER_MODEL = "accounts.User"

# Axes backend must come first so lockouts are enforced.
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "dashboard:home"
LOGOUT_REDIRECT_URL = "accounts:login"

# Argon2 first: strongest available hasher. Legacy hashers kept for verifying
# any previously-stored passwords without breaking logins.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
]

@@ -28,9 +226,6 @@
TIME_ZONE = env("DJANGO_TIME_ZONE", default="UTC")
USE_I18N = True
USE_TZ = True

from django.utils.translation import gettext_lazy as _  # noqa: E402

# The two supported interface languages. Macedonian ("mk") ships with a full
# translation catalog compiled from locale/mk/LC_MESSAGES/django.xlf.
#
@@ -42,8 +237,6 @@
# initialized before the apps registry is ready"), which breaks the build. An
# endonym is the same in every UI language anyway, so it needs no translation.
LANGUAGES = [
    ("en", _("English")),
    ("mk", _("Macedonian")),
    ("en", "English"),
    ("mk", "Македонски"),
]
@@ -122,7 +315,6 @@
# Messages -> CSS classes
# ---------------------------------------------------------------------------
from django.contrib.messages import constants as message_constants  # noqa: E402

MESSAGE_TAGS = {
    message_constants.DEBUG: "debug",
    message_constants.INFO: "info",
@@ -176,7 +368,6 @@
    "en": (STORE_CURRENCY, STORE_CURRENCY_SYMBOL, False, 2),
    "mk": ("MKD", "ден", True, 0),
}

# ---------------------------------------------------------------------------
# Loyalty / store-card points
# ---------------------------------------------------------------------------
@@ -188,3 +379,4 @@
# grocery store's thin margins sit at the low end — so the default of 1% (1
# point per 100 ден spent) keeps the programme profitable ("in plus").
LOYALTY_POINTS_EARN_PERCENT = env("LOYALTY_POINTS_EARN_PERCENT")

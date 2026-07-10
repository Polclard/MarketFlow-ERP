#!/usr/bin/env bash
#
# Build step for deploying MarketFlow ERP to Vercel.
#
# Vercel installs requirements.txt automatically and then runs this script as
# the project's build command. It performs the three tasks a Django app needs
# before its serverless function can serve traffic:
#
#   1. collectstatic — gather CSS/JS into STATIC_ROOT so WhiteNoise can serve
#      them. The production manifest storage backend REQUIRES this; without it
#      every page that references {% static %} raises a 500.
#   2. migrate       — apply migrations to the external Postgres database
#      (Vercel's filesystem is read-only/ephemeral, so SQLite cannot be used).
#   3. superuser     — create the initial admin from DJANGO_SUPERUSER_* env vars
#      so you can log in on the very first deploy. Re-running is harmless: it
#      just reports that the user already exists.
#
set -e
set -o pipefail

# Vercel's build image may expose the interpreter as `python` or `python3`.
PY="$(command -v python || command -v python3)"

echo "▸ collectstatic"
"$PY" manage.py collectstatic --noinput

echo "▸ migrate"
"$PY" manage.py migrate --noinput

echo "▸ ensure superuser"
"$PY" manage.py createsuperuser --noinput \
  || echo "  (superuser step skipped — it already exists, or DJANGO_SUPERUSER_* is not set)"

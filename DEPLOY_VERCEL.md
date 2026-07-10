# Deploying MarketFlow ERP to Vercel (free tier)

MarketFlow is a database-backed Django app. Vercel runs it as a **serverless
function** with a read-only, ephemeral filesystem, so two things must live
*outside* Vercel:

- **The database.** SQLite cannot persist on Vercel. Use a free **Neon Postgres**
  database (Vercel's native Postgres partner — no credit card required).
- **Uploaded product photos.** These also can't persist on serverless. Everything
  else works without them; add free **Vercel Blob** storage later if you need
  image uploads.

Everything below stays on free plans: **Vercel Hobby + Neon free tier.**

The repo is already configured for this:

- `vercel.json` — runs `bin/vercel_build.sh` as the build.
- `bin/vercel_build.sh` — `collectstatic` (static assets) → `migrate` (schema) →
  create the initial admin from `DJANGO_SUPERUSER_*`.
- `config/settings.py` — auto-detects Vercel (`VERCEL=1`): reads the Neon
  connection string, trusts `*.vercel.app` hosts, and uses serverless-safe DB
  settings. `requirements.txt` includes the Postgres driver (`psycopg`).

---

## One-time setup in the Vercel dashboard

### 1. Import the repository
New Project → import `polclard/marketflow-erp`. Vercel auto-detects **Django**.
(If it shows "Other", set the Framework Preset to **Django**.) Leave the build
settings alone — `vercel.json` handles them. Don't deploy yet; add storage and
env vars first (step 2–3) so the first build succeeds.

### 2. Add the free Postgres database
Project → **Storage** → **Create Database** → **Neon (Postgres)** → Free plan →
connect it to this project. This automatically adds `DATABASE_URL` (and
`POSTGRES_URL`) to the project's environment variables — the app reads either.

### 3. Add the environment variables
Project → **Settings** → **Environment Variables** (apply to all environments):

| Name | Value |
| --- | --- |
| `DJANGO_SECRET_KEY` | a unique 50+ char secret (generate one — see below) |
| `DJANGO_DEBUG` | `False` |
| `DJANGO_SUPERUSER_USERNAME` | the admin login you want, e.g. `admin` |
| `DJANGO_SUPERUSER_EMAIL` | a valid email, e.g. `you@example.com` |
| `DJANGO_SUPERUSER_PASSWORD` | a strong admin password |

Generate a secret key locally with:

```bash
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

You do **not** need to set `DJANGO_ALLOWED_HOSTS` or `DJANGO_CSRF_TRUSTED_ORIGINS`
— the app trusts the assigned `*.vercel.app` hostnames automatically.

### 4. Deploy
Trigger a deployment (Deploy button, or push to the production branch). The build
runs `collectstatic` + `migrate` + creates your admin. When it finishes, open the
deployment URL:

- `https://<your-app>.vercel.app/healthz/` → `{"status": "ok"}` (liveness).
- `https://<your-app>.vercel.app/accounts/login/` → sign in with the superuser
  credentials from step 3.

> **Production branch:** Vercel builds **production** from your default branch
> (`main`). The deployment config lives on the `claude/vercel-free-deployment-6qpi8x`
> branch, so either merge it into `main`, or point Vercel's Production Branch at
> that branch (Settings → Git).

---

## Notes & limits (free tier)

- **Cold starts:** the first request after idle takes a second or two to boot
  Django. Normal for serverless.
- **Product image uploads** are disabled in practice (nowhere to persist them).
  To enable: add Vercel Blob (1 GB free) + `django-storages` and point
  `DEFAULT_FILE_STORAGE`/`MEDIA` at it.
- **Migrations run during every build.** They're idempotent; a build with no new
  migrations is a no-op. The superuser step is also safe to re-run.
- **Rotating the admin password:** change `DJANGO_SUPERUSER_PASSWORD` in the
  dashboard, or (better) change it in the app after first login. The build only
  *creates* the admin the first time; it won't overwrite an existing one.

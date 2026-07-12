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

- `https://<your-app>.vercel.app/healthz/` → `{"status": "ok"}` (liveness — the
  process is up; no database access).
- `https://<your-app>.vercel.app/readyz/` → `{"status": "ok", "database": "ok"}`
  (readiness — runs a `SELECT 1`, so it returns HTTP 503 when the database is
  unreachable, e.g. the pooler is down or migrations are pending). Point uptime
  monitors / load-balancer health checks at this one.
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
- **Product image uploads** are supported via Vercel Blob — see the section
  below. Without a Blob store connected, the app runs fine but new photo uploads
  have nowhere to persist.
- **Migrations run during every build.** They're idempotent; a build with no new
  migrations is a no-op. The superuser step is also safe to re-run.
- **Rotating the admin password:** change `DJANGO_SUPERUSER_PASSWORD` in the
  dashboard, or (better) change it in the app after first login. The build only
  *creates* the admin the first time; it won't overwrite an existing one.

---

## Product photo uploads with Vercel Blob (free)

Uploaded images can't live on the serverless filesystem, so the app stores them
in **Vercel Blob** (free tier: 1 GB) and serves them from Blob's public CDN. The
code is already wired: `config/storages.py` is a Django storage backend that
activates automatically when `BLOB_READ_WRITE_TOKEN` is present, and
`requirements.txt` includes the `vercel_blob` driver. Locally (no token) the app
keeps using filesystem storage, so development is unchanged.

To turn it on:

1. **Create the Blob store.** Vercel dashboard → your project → **Storage** →
   **Create Database** → **Blob** → give it a name → **Create**. Then
   **Connect** it to this project (all environments).
2. That automatically adds the **`BLOB_READ_WRITE_TOKEN`** environment variable
   to the project. You don't need to set anything by hand.
3. **Redeploy** (Deploy button or push a commit). On boot the app detects the
   token and routes product-photo uploads to Blob.
4. Verify: in the app, edit a product and upload a photo. It should save and the
   image should render from a `https://<store>.public.blob.vercel-storage.com/…`
   URL.

Notes:
- Each upload gets a random suffix, so re-uploading never overwrites an existing
  object. Replacing a product's photo leaves the old blob in the store (Django
  doesn't auto-delete old files); prune them from the Blob dashboard if needed.
- Only product images use this storage. Static assets (CSS/JS) are unaffected —
  they're still served by WhiteNoise.

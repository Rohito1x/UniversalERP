# Azure Deployment Guide — Universal ERP SaaS (`NamasteInfosys`)

Target Azure Environment:
- **Subscription ID:** `76e76b99-fbd2-4735-83a5-e873d6c19736`
- **Resource Group:** `DefaultResourceGroup-CID`
- **Web App (Linux):** `NamasteInfosys`
- **GitHub Repository:** `https://github.com/Rohito1x/UniversalERP`
- **CI/CD Workflow:** `.github/workflows/deploy-azure.yml`
- **Compose Spec:** `docker-compose.azure.yml`

---

## Architecture on Azure

Azure App Service (`NamasteInfosys`) runs the **3 stateless containers** (`frontend`, `backend`, `celery-worker`) backed by managed Azure data services:

- **PostgreSQL 17 Flexible Server** (enforces `ENABLE + FORCE ROW LEVEL SECURITY` with least-privilege `erp_app` & `erp_migrator` roles)
- **Azure Cache for Redis** (TLS `rediss://` for sessions, rate limits, module cache, Celery broker/results)
- **S3-Compatible Storage** (Cloudflare R2, AWS S3, or private MinIO — used for logos, documents, invoices)
- **Brevo Transactional Email** (for OTP sign-in, email verification, password reset)

---

## Step 1 — Provision PostgreSQL 17 Flexible Server

In `DefaultResourceGroup-CID`, create **Azure Database for PostgreSQL — Flexible Server** (version **17**), database `universal_erp`.

Connect as the server admin and create the **separated least-privilege roles** (`NOSUPERUSER`, `NOBYPASSRLS`):

```sql
CREATE ROLE erp_migrator WITH LOGIN PASSWORD '<STRONG_MIGRATOR_PASSWORD>' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE erp_app      WITH LOGIN PASSWORD '<STRONG_APP_PASSWORD>'      NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

ALTER DATABASE universal_erp OWNER TO erp_migrator;
GRANT ALL PRIVILEGES ON DATABASE universal_erp TO erp_migrator;
GRANT CONNECT ON DATABASE universal_erp TO erp_app;
```

Run migrations **once per release** from a trusted runner using `erp_migrator` (never from the runtime API):

```powershell
$env:MIGRATION_DATABASE_URL="postgresql+psycopg://erp_migrator:<STRONG_MIGRATOR_PASSWORD>@<SERVER>.postgres.database.azure.com:5432/universal_erp?sslmode=require"
Set-Location backend
uv run alembic upgrade head
```

Expected Alembic head: **`0015_brevo_email_otp_auth`**.

---

## Step 2 — Provision Azure Cache for Redis

Create **Azure Cache for Redis** in the same region as `NamasteInfosys` (enable TLS port `6380`). Connection format:

```env
REDIS_URL=rediss://:<REDIS_PRIMARY_KEY>@<NAME>.redis.cache.windows.net:6380/0?ssl_cert_reqs=required
CELERY_BROKER_URL=rediss://:<REDIS_PRIMARY_KEY>@<NAME>.redis.cache.windows.net:6380/1?ssl_cert_reqs=required
CELERY_RESULT_BACKEND=rediss://:<REDIS_PRIMARY_KEY>@<NAME>.redis.cache.windows.net:6380/2?ssl_cert_reqs=required
```

---

## Step 3 — Configure `NamasteInfosys` Application Settings

In **Azure Portal → `NamasteInfosys` → Settings → Environment variables**, add:

| Setting | Value |
| --- | --- |
| `WEBSITES_PORT` | `3000` |
| `SECRET_KEY` | 64-char random hex (`openssl rand -hex 32`) |
| `JWT_SECRET_KEY` | 64-char random hex (different from `SECRET_KEY`) |
| `MFA_ENCRYPTION_KEY` | Fernet key |
| `CORS_ORIGINS` | `https://namasteinfosys.azurewebsites.net` |
| `DATABASE_URL` | `postgresql+psycopg://erp_app:<PASS>@<SERVER>.postgres.database.azure.com:5432/universal_erp?sslmode=require` |
| `REDIS_URL` | `rediss://:...6380/0?ssl_cert_reqs=required` |
| `CELERY_BROKER_URL` | `rediss://:...6380/1?ssl_cert_reqs=required` |
| `CELERY_RESULT_BACKEND` | `rediss://:...6380/2?ssl_cert_reqs=required` |
| `S3_ENDPOINT_URL` | Your S3 / R2 endpoint |
| `S3_REGION` | e.g. `ap-south-1` |
| `S3_BUCKET_NAME` | Your private bucket |
| `S3_ACCESS_KEY_ID` | Bucket access key |
| `S3_SECRET_ACCESS_KEY` | Bucket secret key |
| `BREVO_API_KEY` | Your `universal-erp-otp` Brevo key |
| `BREVO_SENDER_EMAIL` | Verified sender email (custom domain recommended for prod) |
| `BREVO_SENDER_NAME` | `Universal ERP SaaS` |

*(For production, store secrets in **Azure Key Vault** and reference them via `@Microsoft.KeyVault(...)`.)*

> **Tier Note:** Multi-container Compose requires **App Service Plan B1 or higher** (Linux). Free (`F1`) does not support multi-container Compose. Also enable **Always On** so `celery-worker` stays running.

---

## Step 4 — Configure GitHub Actions OIDC Secrets

In **GitHub → `Rohito1x/UniversalERP` → Settings → Secrets and variables → Actions**, add:

- `AZURE_CLIENT_ID` — Entra ID app registration client ID (with federated credential for `repo:Rohito1x/UniversalERP:environment:production`)
- `AZURE_TENANT_ID` — Entra ID tenant ID
- `AZURE_SUBSCRIPTION_ID` — `76e76b99-fbd2-4735-83a5-e873d6c19736`

Then configure **`NamasteInfosys` → Deployment Center**:
- Source: **Container Registry** → **GitHub Container Registry** (`ghcr.io`)
- Enable pulling `ghcr.io/rohito1x/universalerp-frontend:latest` and `ghcr.io/rohito1x/universalerp-backend:latest` (make packages public or supply a `DOCKER_REGISTRY_SERVER_PASSWORD` read:packages PAT).

---

## Step 5 — Deploy & Smoke Check

1. Open **GitHub → Actions → Deploy to Azure App Service → Run workflow**.
2. Choose `multi-container` (default) and click **Run workflow**.
3. The workflow builds immutable images, pushes to GHCR, deploys `docker-compose.azure.yml` to `NamasteInfosys`, and polls `/api/v1/health/ready`.
4. Verify live endpoints:
   - `https://namasteinfosys.azurewebsites.net/api/v1/health/ready` → `status: "ok"`, `database.detail: "0015_brevo_email_otp_auth"`
   - `https://namasteinfosys.azurewebsites.net/api/v1/platforms` → `20` platforms
   - `https://namasteinfosys.azurewebsites.net/api/v1/auth/otp/status` → `configured: true`
   - `https://namasteinfosys.azurewebsites.net/auth` → Sign-in + Brevo Email OTP UI

---

## Rollback

Promote a previous immutable tag (`sha-<prev>`) in GHCR or re-run `.github/workflows/deploy-azure.yml` from the previous commit SHA. Always take a PostgreSQL backup before running schema migrations.

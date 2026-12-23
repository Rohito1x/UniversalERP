# Azure Deployment Guide — Universal ERP SaaS (`NamasteInfosys`)

Target Azure Environment:
- **Subscription ID:** `76e76b99-fbd2-4735-83a5-e873d6c19736`
- **Resource Group:** `DefaultResourceGroup-CID`
- **Web App (Linux):** `NamasteInfosys`
- **Custom Domain (Hostinger):** `namasteinfosys.in`
- **GitHub Repository:** `https://github.com/Rohito1x/UniversalERP`
- **CI/CD Workflow:** `.github/workflows/deploy-azure.yml`
- **Compose Spec:** `docker-compose.azure.yml`

---

## Architecture on Azure

Azure App Service (`NamasteInfosys`) runs **4 stateless containers** behind Azure's TLS edge (`HTTPS Only = On`, `WEBSITES_PORT = 80`):

- **`proxy`** (`infrastructure/nginx/Dockerfile.azure` — self-contained Nginx 1.27, no bind-mounts): serves HTTP on port `80`, applies per-IP rate limiting (with RFC1918 `real_ip` trust) and `15m` upload cap, routes `/api/v1/restaurant/ws/*` with WebSocket upgrade headers (`3600s` idle timeout), `/api/*` to `backend:8000`, and `/` to `frontend:3000`.
- **`frontend`** (Next.js 15.5 standalone, internal port `3000`).
- **`backend`** (FastAPI + Uvicorn multi-worker with trusted `--forwarded-allow-ips`, internal port `8000`).
- **`celery-worker`** (async jobs, Redis broker/results).

Backed by managed data services:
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

Migrations run automatically inside `.github/workflows/deploy-azure.yml` (when `run_migrations=true`) using the exact immutable `sha-<12>` backend image and the `MIGRATION_DATABASE_URL` GitHub secret **before** traffic switches. Expected Alembic head: **`0015_brevo_email_otp_auth`**.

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
| `WEBSITES_PORT` | `80` *(routes to `proxy` Nginx container for REST + WebSocket KDS + Next.js)* |
| `UVICORN_WORKERS` | `2` *(tune per App Service plan vCPUs/RAM)* |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` |
| `SECRET_KEY` | 64-char random hex (`openssl rand -hex 32`) |
| `JWT_SECRET_KEY` | 64-char random hex (different from `SECRET_KEY`) |
| `MFA_ENCRYPTION_KEY` | Fernet key |
| `CORS_ORIGINS` | `https://namasteinfosys.in` *(comma-separate `https://<defaultHostName>` if testing both during cutover)* |
| `COOKIE_DOMAIN` | *(leave empty for host-only cookies, recommended)* |
| `DATABASE_URL` | `postgresql+psycopg://erp_app:<PASS>@<SERVER>.postgres.database.azure.com:5432/universal_erp?sslmode=require` |
| `REDIS_URL` | `rediss://:...6380/0?ssl_cert_reqs=required` |
| `CELERY_BROKER_URL` | `rediss://:...6380/1?ssl_cert_reqs=required` |
| `CELERY_RESULT_BACKEND` | `rediss://:...6380/2?ssl_cert_reqs=required` |
| `S3_ENDPOINT_URL` | Your S3 / R2 endpoint |
| `S3_REGION` | e.g. `ap-south-1` |
| `S3_BUCKET_NAME` | Your private bucket |
| `S3_ACCESS_KEY_ID` | Bucket access key |
| `S3_SECRET_ACCESS_KEY` | Bucket secret key |
| `CLAMAV_HOST` | *(optional — leave empty if no ClamAV daemon is deployed)* |
| `BREVO_API_KEY` | Your `universal-erp-otp` Brevo key |
| `BREVO_SENDER_EMAIL` | Verified sender email (authenticate your Hostinger domain in Brevo for best deliverability) |
| `BREVO_SENDER_NAME` | `Universal ERP SaaS` |

*(For production, store secrets in **Azure Key Vault** and reference them via `@Microsoft.KeyVault(...)`.)*

> **Tier & TLS Notes:** Multi-container Compose requires **App Service Plan B1 or higher** (Linux). Free (`F1`) does not support multi-container Compose. Enable **HTTPS Only = On** and **Always On = On** so `celery-worker` stays running.

---

## Step 4 — Connect Your Hostinger Custom Domain (Free Azure Managed TLS)

Replace `<DEFAULT_HOSTNAME>` with the exact `defaultHostName` from `az webapp show -g DefaultResourceGroup-CID -n NamasteInfosys --query defaultHostName -o tsv`, `<APP_IP>` with Azure's inbound IP, and `<ASUID>` with the **Custom Domain Verification ID** shown under **Azure Portal → `NamasteInfosys` → Settings → Custom domains**.

### Apex / Root Domain — `namasteinfosys.in` (active on Hostinger)
In **Hostinger hPanel → Domains → `namasteinfosys.in` → DNS / Nameservers → Manage DNS records**:

| Action | Type | Name | Target / Value | TTL |
| --- | --- | --- | --- | --- |
| Replace existing `2.57.91.91` | `A` | `@` | `<APP_IP>` | `300` |
| Add | `TXT` | `asuid` | `<ASUID>` | `300` |

*(Existing `CNAME www -> namasteinfosys.com` stays untouched unless you explicitly want `www.namasteinfosys.in` to also point to Azure.)*

### Optional Subdomain (e.g., `erp.namasteinfosys.in`)
| Type | Name | Target / Value | TTL |
| --- | --- | --- | --- |
| `CNAME` | `erp` | `<DEFAULT_HOSTNAME>` | `300` |
| `TXT` | `asuid.erp` | `<ASUID>` | `300` |

### Bind & Enable Free HTTPS in Azure
1. Once DNS propagates, open **Azure Portal → `NamasteInfosys` → Settings → Custom domains → Add custom domain**.
2. Choose **All other domain services**, enter `namasteinfosys.in`, click **Validate**, then **Add**.
3. Click **Add binding** → choose **App Service Managed Certificate** (free, auto-renewed) → **SNI SSL**.
4. Update `CORS_ORIGINS` on `NamasteInfosys` to `https://namasteinfosys.in` and add GitHub repository variable `CUSTOM_DOMAIN=namasteinfosys.in` so post-deploy smoke checks hit your custom domain.
5. *(Recommended for OTP deliverability)* In **Brevo → Senders, Domains & Dedicated IPs → Domains**, add `namasteinfosys.in` and copy Brevo's **DKIM (`TXT`/`CNAME`)**, **Brevo code (`TXT`)**, and **DMARC (`TXT _dmarc`)** records into Hostinger DNS.

---

## Step 5 — Configure GitHub Actions OIDC Secrets & Variables

In **GitHub → `Rohito1x/UniversalERP` → Settings → Secrets and variables → Actions**:

**Secrets:**
- `AZURE_CLIENT_ID` — Entra ID app registration client ID (federated credential for `repo:Rohito1x/UniversalERP:environment:production`)
- `AZURE_TENANT_ID` — Entra ID tenant ID
- `AZURE_SUBSCRIPTION_ID` — `76e76b99-fbd2-4735-83a5-e873d6c19736`
- `MIGRATION_DATABASE_URL` — `postgresql+psycopg://erp_migrator:<PASS>@<SERVER>.postgres.database.azure.com:5432/universal_erp?sslmode=require`

**Variables (optional):**
- `CUSTOM_DOMAIN` — `namasteinfosys.in` (if unset, smoke check queries `defaultHostName` from Azure CLI).

Then configure **`NamasteInfosys` → Deployment Center**:
- Source: **Container Registry** → **GitHub Container Registry** (`ghcr.io`)
- Enable pulling `ghcr.io/rohito1x/universalerp-proxy`, `ghcr.io/rohito1x/universalerp-frontend`, and `ghcr.io/rohito1x/universalerp-backend` (make packages public or supply a `DOCKER_REGISTRY_SERVER_PASSWORD` `read:packages` PAT).

---

## Step 6 — Deploy & Smoke Check

1. Open **GitHub → Actions → Deploy to Azure App Service → Run workflow**.
2. Choose `multi-container` (default), keep `run_migrations=true` and `run_smoke_check=true`, and click **Run workflow**.
3. The workflow builds immutable `sha-<12>` images for `backend`, `frontend`, and `proxy`, pushes to GHCR, runs `alembic upgrade head` using `erp_migrator`, renders `docker-compose.azure.rendered.yml` with the exact `sha-<12>` tag, deploys to `NamasteInfosys`, and polls `https://<CUSTOM_DOMAIN or defaultHostName>/api/v1/health/ready`.
4. Verify live endpoints:
   - `/api/v1/health/ready` → `status: "ok"`, `database.detail: "0015_brevo_email_otp_auth"`
   - `/api/v1/platforms` → `20` platforms
   - `/api/v1/auth/otp/status` → `configured: true`
   - `/auth` → Sign-in + Brevo Email OTP UI

---

## Rollback

Re-run `.github/workflows/deploy-azure.yml` from the previous known-good commit SHA (immutable `sha-<prev>` tags stay preserved in GHCR). Always take a PostgreSQL backup before running schema migrations.

# DriftGuard API — Deploy Runbook

## Free tier (default target) — idle cost ≈ €0

```
GitHub App ──webhook──▶ Cloud Run  driftguard-api   (min 0 / max 2, 1 vCPU, 1Gi, request-based billing)
                          │ HMAC verify + delivery dedup (Postgres)
                          │ enqueue (~100 ms) ──▶ Cloud Tasks  driftguard-analysis  (2 concurrent, 3 attempts)
                          │                              │ OIDC-signed POST (runtime SA)
                          ◀──────────────────────────────┘ /api/v1/internal/tasks/github-pr → analysis runs in-request
                          ▼
                     Neon Free (Postgres + pgvector, scale-to-zero)

Vercel (web) ──▶ Cloud Run API            Cloud Run Job driftguard-migrate ── alembic upgrade head (per deploy)
```

Why this shape:
- **No Redis/Celery.** Worker + broker were the always-on cost. `CELERY_ENABLED=false`; Redis-backed live events degrade to no-op.
- **Cloud Tasks instead of `BackgroundTasks`.** With request-based billing, Cloud Run allocates CPU only during requests, so work scheduled after the webhook response starves. The task calls back into the same service, so the analysis runs inside a billed request and gets retries.
- **Migrations in a Job, not at boot.** Keeps cold start short (GitHub drops webhook deliveries after 10 s).

Free allowances this relies on (per billing account, monthly):

| Service | Free | Pricing page |
|---|---|---|
| Cloud Run (request-based) | 180k vCPU-s, 360k GiB-s, 2M requests (Tier 1 regions pricing → `europe-west1`) | cloud.google.com/run/pricing |
| Cloud Tasks | 1M billable operations | cloud.google.com/tasks/pricing |
| Secret Manager | 6 active secret versions, 10k access ops | cloud.google.com/secret-manager/pricing |
| Artifact Registry | 0.5 GB storage (cleanup policy keeps 2 images) | cloud.google.com/artifact-registry/pricing |
| Neon Free | 100 CU-hours/project, 1 GB storage/project, scale-to-zero after 5 min, pgvector | neon.com/faqs/free-plan-limits-and-quotas |

Free tier still requires a billing account linked to the project. Usage beyond it is billed — set a budget alert (step F1).

### Scripted path (F1–F7)

From [Google Cloud Shell](https://shell.cloud.google.com) (gcloud, terraform and gh preinstalled), with a Neon
project created (F3) and a GitHub App private key uploaded to `~`:

```bash
git clone https://github.com/UP2CLOUD/driftguard && cd driftguard
./scripts/deploy_free.sh <PROJECT_ID> ~/<app-key>.pem
```

It also registers the App's existing installations in the new database: without that, PRs from
installations created before the database existed are dropped (`analysis_no_org`) and get no check.
Only the Vercel variables are left to set by hand. The manual steps are below.

### F1. Project + budget guard

```bash
export PROJECT_ID=driftguard-prod REGION=europe-west1
export BILLING_ACCOUNT=$(gcloud billing accounts list --format="value(name.basename())" | head -1)
gcloud projects create $PROJECT_ID --name="DriftGuard"
gcloud billing projects link $PROJECT_ID --billing-account=$BILLING_ACCOUNT
gcloud config set project $PROJECT_ID
# Amount currency must match the billing account currency.
gcloud billing budgets create --billing-account=$BILLING_ACCOUNT \
  --display-name=driftguard-free-guard --budget-amount=1EUR \
  --threshold-rule=percent=0.5 --threshold-rule=percent=1.0
```

### F2. Bootstrap (owner credentials, once)

```bash
cd infra/terraform/bootstrap
terraform init
terraform apply -var="gcp_project=$PROJECT_ID" -var="region=$REGION" -var="github_repo=UP2CLOUD/driftguard"
```

Creates tfstate bucket, Artifact Registry (with cleanup), deployer SA + WIF, secret placeholders,
runtime SA `driftguard-runtime`, Cloud Tasks queue `driftguard-analysis` and the IAM between them.
The CI deployer never gets IAM-admin or Cloud Tasks-admin rights.

### F3. Neon

Create a project (region close to `europe-west1`, e.g. AWS eu-central-1). Copy the **direct** connection
string (host without `-pooler`): asyncpg prepared statements and PgBouncer transaction pooling don't mix,
and 2 instances × `DB_POOL_SIZE=5` (+ overflow) stays well inside the direct connection limit.
Paste the URL as Neon gives it — `sslmode`/`channel_binding` are normalized for asyncpg by the app.

### F4. Secrets (exactly the free 6)

```bash
add() { printf '%s' "$2" | gcloud secrets versions add "$1" --data-file=-; }
add driftguard-database-url       "$NEON_URL"
add driftguard-secret-key         "$SECRET_KEY"        # SAME value as Vercel's SECRET_KEY (dashboard JWTs)
add driftguard-gh-app-id          "$GITHUB_APP_ID"
gcloud secrets versions add driftguard-gh-app-pk --data-file=./driftguard.private-key.pem
add driftguard-gh-webhook-secret  "$GITHUB_WEBHOOK_SECRET"
add driftguard-anthropic-key      "$ANTHROPIC_API_KEY" # or set extra_secret_env = {} in envs/free
```

Every secret referenced by `envs/free` must have a version, or the deploy fails.

### F5. GitHub Actions variables

```bash
cd infra/terraform/bootstrap
gh variable set GCP_PROJECT      -R UP2CLOUD/driftguard -b "$PROJECT_ID"
gh variable set GCP_REGION       -R UP2CLOUD/driftguard -b "$REGION"
gh variable set GCP_WIF_PROVIDER -R UP2CLOUD/driftguard -b "$(terraform output -raw wif_provider)"
gh variable set GCP_DEPLOYER_SA  -R UP2CLOUD/driftguard -b "$(terraform output -raw deployer_sa)"
```

### F6. Deploy

```bash
gh workflow run deploy-api.yml -R UP2CLOUD/driftguard -f environment=free
```

After this, every push to `main` touching `apps/api/**` deploys automatically:
CI → build/push → migrate job → Cloud Run revision → smoke test.
Until `GCP_PROJECT` is set, the workflow skips silently.

### F7. Re-point clients

```bash
cd infra/terraform/envs/free
terraform init -backend-config="bucket=$PROJECT_ID-tfstate" -backend-config="prefix=envs/free"
terraform output -raw api_url
terraform output -raw github_webhook_url
```

- Vercel: `NEXT_PUBLIC_API_URL=<api_url>`, then redeploy (`NEXT_PUBLIC_*` is inlined at build).
- GitHub App → Webhook URL: `<github_webhook_url>`.
- Stripe → webhook endpoint `<api_url>/api/v1/webhooks/stripe` (add Stripe secrets via `extra_secret_env`).

### Known trade-offs

- Cold start on the first webhook after idle (~seconds). GitHub does not retry failed deliveries;
  redeliver from the App's *Advanced* tab if one times out.
- No WebSocket live event stream (needs Redis). Dashboard data still loads from Postgres.
- `max_instances=2` + queue concurrency 2 cap throughput — raise only when usage justifies paying.

---

# Full stack (envs/dev, envs/prod)

Always-on API + Celery worker + Redis. Not free (see Costs at the end).

## Prerequisites

```bash
brew install google-cloud-sdk terraform
gcloud auth login
gcloud auth application-default login
```

---

## Step 1 — Create GCP project

```bash
export PROJECT_ID=driftguard-prod   # change if taken
export REGION=europe-west1
export BILLING_ACCOUNT=$(gcloud billing accounts list --format="value(name)" | head -1)

gcloud projects create $PROJECT_ID --name="DriftGuard"
gcloud billing projects link $PROJECT_ID --billing-account=$BILLING_ACCOUNT
gcloud config set project $PROJECT_ID
```

---

## Step 2 — Bootstrap infra (APIs + tfstate + SA + WIF)

```bash
cd infra/terraform/bootstrap

# First apply — no remote state yet (bootstraps the bucket)
terraform init
terraform apply \
  -var="gcp_project=$PROJECT_ID" \
  -var="region=$REGION" \
  -var="github_org=UP2CLOUD" \
  -var="github_repo=driftguard"
```

This creates:
- GCS bucket `$PROJECT_ID-tfstate` (versioned, audit-logged)
- Artifact Registry repo `driftguard`
- Service account `driftguard-deployer` with minimal roles
- Workload Identity Federation pool for GitHub Actions (keyless)

Outputs you need for Step 4:
```bash
terraform output wif_provider   # → GCP_WIF_PROVIDER
terraform output deployer_sa    # → GCP_DEPLOYER_SA
```

---

## Step 3 — Provision external services

### 3a. Postgres (Neon — recommended for cost)

```
1. https://neon.tech → New project → "driftguard-prod" → Region: eu-central-1
2. Copy connection string (pooler URL):
   postgresql+asyncpg://user:pass@ep-xxx.eu-central-1.aws.neon.tech/neondb?sslmode=require
```

### 3b. Redis (Upstash)

```
1. https://console.upstash.com → New database → EU region → TLS enabled
2. Copy: rediss://default:<password>@<host>.upstash.io:6379
```

### 3c. Cloudflare R2 (plan outputs)

```
1. Cloudflare dashboard → R2 → Create bucket "driftguard-plans"
2. R2 → Manage API tokens → Create token (Object Read & Write)
3. Endpoint: https://<account_id>.r2.cloudflarestorage.com
```

### 3d. Other services

| Service | Action |
|---|---|
| **Anthropic** | https://console.anthropic.com → API keys |
| **Infracost** | `infracost auth login` → copy key |
| **Resend** | https://resend.com → Add domain driftguard.io → API key |
| **Sentry** | https://sentry.io → New project "driftguard-api" → DSN |
| **PostHog** | https://eu.posthog.com → New project → API key |
| **Stripe** | Already configured — get webhook secret for Cloud Run URL |

---

## Step 4 — Write secrets to Secret Manager

```bash
# Helper
secret() { echo -n "$2" | gcloud secrets versions add "$1" --data-file=- 2>/dev/null \
  || echo -n "$2" | gcloud secrets create "$1" --data-file=- --replication-policy=automatic; }

# Core
secret driftguard-database-url  "postgresql+asyncpg://..."
secret driftguard-redis-url      "rediss://default:...@...upstash.io:6379"
secret driftguard-secret-key     "$(openssl rand -base64 32)"

# GitHub App (from apps/api/.env.local)
secret driftguard-gh-app-id       "3956536"  # App pinned in main's required check
secret driftguard-gh-webhook-secret "<YOUR_GITHUB_APP_WEBHOOK_SECRET>"
# Generate with: openssl rand -hex 32 — and never paste the real value
# into this file. One was committed here once and is still in git
# history; see docs/SECRET_ROTATION.md.
# Private key — keep newlines as \n
secret driftguard-gh-app-pk       "$(cat path/to/driftguard-app-private-key.pem | awk 'NF {printf "%s\\n", $0}')"

# AI + tools
secret driftguard-anthropic-key   "sk-ant-..."
secret driftguard-openai-key      "sk-..."       # optional fallback
secret driftguard-infracost-key   "ico_..."

# Observability + comms
secret driftguard-resend-key      "re_..."
secret driftguard-sentry-dsn      "https://...@sentry.io/..."
secret driftguard-posthog-key     "phc_..."

# R2
secret driftguard-r2-endpoint     "https://<account>.r2.cloudflarestorage.com"
secret driftguard-r2-access-key   "..."
secret driftguard-r2-secret-key   "..."

# Billing
secret driftguard-stripe-secret          "sk_live_..."
secret driftguard-stripe-webhook-secret  "whsec_..."
```

---

## Step 5 — Set GitHub Actions secrets/vars

Go to: **github.com/UP2CLOUD/driftguard → Settings → Secrets and variables → Actions**

### Repository variables (`vars.*`)
```
GCP_PROJECT   = driftguard-prod
GCP_REGION    = europe-west1
```

### Repository secrets (`secrets.*`)
```
GCP_WIF_PROVIDER  = projects/<number>/locations/global/workloadIdentityPools/github-pool/providers/github-provider
GCP_DEPLOYER_SA   = driftguard-deployer@driftguard-prod.iam.gserviceaccount.com
```

---

## Step 6 — Run database migrations

```bash
# Temporary: port-forward via Cloud Run or connect directly to Neon
cd apps/api
DATABASE_URL="postgresql+asyncpg://..." uv run alembic upgrade head
```

This applies:
- `001_init_schema.py` — orgs, repos, PRs, analyses, findings, audit_log
- `002_pgvector_embeddings.py` — incident_embeddings with 384-d vector column

---

## Step 7 — Deploy

```bash
# From GitHub: Actions → deploy-api → Run workflow → environment: dev
# Or from CLI:
gh workflow run deploy-api.yml -f environment=dev
```

The workflow:
1. Runs CI (ruff + 53 pytest tests)
2. Validates Terraform
3. Authenticates to GCP via WIF (keyless — no service account key stored)
4. Builds Docker image → pushes to Artifact Registry
5. `terraform apply` — deploys API + Worker Cloud Run services
6. Smoke tests `/api/v1/health`

---

## Step 8 — Configure post-deploy

```bash
# Get the API URL
cd infra/terraform/envs/dev
terraform output api_url
# → https://driftguard-api-xxxx-ew.a.run.app
```

**Update in Vercel:**
```
NEXT_PUBLIC_API_URL = https://driftguard-api-xxxx-ew.a.run.app
SECRET_KEY          = <same value as driftguard-secret-key secret>
```

**Update GitHub App webhook URL:**
→ github.com/organizations/UP2CLOUD/settings/apps/driftguard-reviews
→ Webhook URL: `https://driftguard-api-xxxx-ew.a.run.app/api/v1/webhooks/github`

**Update Stripe webhook endpoint:**
→ dashboard.stripe.com → Webhooks → Add endpoint
→ URL: `https://driftguard-api-xxxx-ew.a.run.app/api/v1/webhooks/stripe`
→ Events: `checkout.session.completed`, `customer.subscription.*`, `invoice.*`

---

## Verify

```bash
# Health
curl https://driftguard-api-xxxx-ew.a.run.app/api/v1/health

# Test webhook (should return 401 without valid signature — correct)
curl -X POST https://driftguard-api-xxxx-ew.a.run.app/api/v1/webhooks/github \
  -H "Content-Type: application/json" \
  -d '{"zen":"test"}'
```

---

## Costs (estimate) — full stack

Free tier env (`envs/free`): ≈ €0 idle; see the allowance table at the top.


| Resource | Monthly |
|---|---|
| Cloud Run API (1 min instance) | ~€8 |
| Cloud Run Worker (1 min instance) | ~€8 |
| Neon Postgres (free tier) | €0 |
| Upstash Redis (free tier) | €0 |
| GCS tfstate | <€1 |
| Artifact Registry | <€1 |
| **Total** | **~€17/mo** |

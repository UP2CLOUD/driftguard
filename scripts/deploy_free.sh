#!/usr/bin/env bash
# Free-tier deploy (DEPLOY.md F1-F7) from Google Cloud Shell. Safe to re-run.
# Usage: ./scripts/deploy_free.sh <PROJECT_ID> <path/to/github-app.pem>
set -euo pipefail

PROJECT_ID="${1:?Usage: $0 <PROJECT_ID> <github-app.pem>}"
PEM="$(realpath "${2:?Usage: $0 <PROJECT_ID> <github-app.pem>}")"
REGION="${REGION:-europe-west1}"
REPO="${GITHUB_REPO:-UP2CLOUD/driftguard}"
export GITHUB_APP_ID="${GITHUB_APP_ID:-3956536}" # App pinned in main's required "DriftGuard" check
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

step() { printf '\n\033[32m▸ %s\033[0m\n' "$*"; }
die() { printf '\033[31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

step "Checking the GitHub App key"
GITHUB_APP_PEM="$PEM" python3 "$ROOT/scripts/connect_github_app.py" --check

step "Checking GitHub access"
gh auth status -h github.com >/dev/null 2>&1 || gh auth login -h github.com -p https -w
[ "$(gh api "repos/$REPO" --jq .permissions.admin)" = "true" ] || die "gh account has no admin access to $REPO"

step "Checking Google Cloud account"
BILLING="${BILLING_ACCOUNT:-$(gcloud billing accounts list --filter=open=true --format='value(name.basename())' --limit=1)}"
[ -n "$BILLING" ] || die "No open billing account. Create one: https://console.cloud.google.com/billing"
echo "account: $(gcloud config get-value account 2>/dev/null)"
echo "project: $PROJECT_ID   region: $REGION   billing: $BILLING"
read -r -p "Create/update resources there? [y/N] " ok
[[ "$ok" =~ ^[Yy]$ ]] || die "Aborted"

step "Project, billing and budget alert"
gcloud projects describe "$PROJECT_ID" >/dev/null 2>&1 || gcloud projects create "$PROJECT_ID" --name=DriftGuard
gcloud billing projects link "$PROJECT_ID" --billing-account="$BILLING" >/dev/null
gcloud config set project "$PROJECT_ID" --quiet
# Terraform reads the project before it can enable these itself.
gcloud services enable cloudresourcemanager.googleapis.com serviceusage.googleapis.com \
  iam.googleapis.com compute.googleapis.com billingbudgets.googleapis.com
if ! grep -qx driftguard-free-guard < <(gcloud billing budgets list --billing-account="$BILLING" --format='value(displayName)'); then
  gcloud billing budgets create --billing-account="$BILLING" --display-name=driftguard-free-guard \
    --budget-amount=1 --filter-projects="projects/$PROJECT_ID" \
    --threshold-rule=percent=0.5 --threshold-rule=percent=1.0 >/dev/null
fi

step "Terraform bootstrap"
cd "$ROOT/infra/terraform/bootstrap"
terraform init -input=false
terraform apply -input=false -auto-approve \
  -var="gcp_project=$PROJECT_ID" -var="region=$REGION" -var="github_repo=$REPO"

has_version() { [ -n "$(gcloud secrets versions list "$1" --filter=state=enabled --limit=1 --format='value(name)')" ]; }
put() { gcloud secrets versions add "$1" --data-file=- >/dev/null && echo "  set $1"; }

step "Secrets (input is hidden; existing ones are kept)"
if ! has_version driftguard-database-url; then
  read -r -s -p "Neon connection string (direct, without -pooler): " v; echo
  [[ "$v" =~ ^postgres(ql)?:// ]] || die "Not a postgres:// URL"
  [[ "$v" != *-pooler* ]] || die "Use the direct URL: turn off connection pooling in Neon"
  printf '%s' "$v" | put driftguard-database-url
fi
if ! has_version driftguard-secret-key; then
  read -r -s -p "SECRET_KEY from Vercel (Enter = generate a new one): " v; echo
  printf '%s' "${v:-$(openssl rand -hex 32)}" | put driftguard-secret-key
fi
if ! has_version driftguard-anthropic-key; then
  read -r -s -p "ANTHROPIC_API_KEY (Enter = rule-based reviews only): " v; echo
  # envs/free needs a version; the reviewer falls back when the key is rejected.
  printf '%s' "${v:-disabled}" | put driftguard-anthropic-key
fi
has_version driftguard-gh-app-id || printf '%s' "$GITHUB_APP_ID" | put driftguard-gh-app-id
has_version driftguard-gh-app-pk || put driftguard-gh-app-pk <"$PEM"
has_version driftguard-gh-webhook-secret || openssl rand -hex 32 | tr -d '\n' | put driftguard-gh-webhook-secret
unset v

step "GitHub Actions variables"
gh variable set GCP_REGION -R "$REPO" -b "$REGION"
gh variable set GCP_WIF_PROVIDER -R "$REPO" -b "$(terraform output -raw wif_provider)"
gh variable set GCP_DEPLOYER_SA -R "$REPO" -b "$(terraform output -raw deployer_sa)"
gh variable set GCP_PROJECT -R "$REPO" -b "$PROJECT_ID"

step "Deploy"
gh workflow run deploy-api.yml -R "$REPO" -f environment=free
sleep 10
RUN_ID=$(gh run list -R "$REPO" --workflow deploy-api.yml --event workflow_dispatch -L 1 --json databaseId --jq '.[0].databaseId')
echo "https://github.com/$REPO/actions/runs/$RUN_ID"
gh run watch "$RUN_ID" -R "$REPO" --exit-status --interval 15 || die "Deploy failed, see the run above"

step "Connecting the GitHub App"
API_URL="https://driftguard-api-$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)').$REGION.run.app"
GITHUB_WEBHOOK_SECRET="$(gcloud secrets versions access latest --secret=driftguard-gh-webhook-secret)" \
  GITHUB_APP_PEM="$PEM" API_URL="$API_URL" python3 "$ROOT/scripts/connect_github_app.py"

step "Done"
echo "API: $API_URL"
echo "Vercel: set NEXT_PUBLIC_API_URL=$API_URL and redeploy."
echo "If SECRET_KEY was generated, copy it to Vercel too:"
echo "  gcloud secrets versions access latest --secret=driftguard-secret-key"

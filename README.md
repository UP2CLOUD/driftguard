# DriftGuard

> **AI Runtime Safety & Institutional Memory Layer for Infrastructure Agents.**
> Deterministically audits Terraform, OpenTofu, Kubernetes, and GitHub Actions for security risks, transitive blast radius, cost delta, and DORA / NIS2 / ISO 27001 compliance — inside your coding agent (`dg mcp`), CI (`uses: UP2CLOUD/driftguard@v1`), and pull requests.

[![API CI](https://github.com/UP2CLOUD/driftguard/actions/workflows/ci-api.yml/badge.svg)](https://github.com/UP2CLOUD/driftguard/actions/workflows/ci-api.yml)
[![CLI & MCP CI](https://github.com/UP2CLOUD/driftguard/actions/workflows/ci-cli.yml/badge.svg)](https://github.com/UP2CLOUD/driftguard/actions/workflows/ci-cli.yml)
[![Web CI](https://github.com/UP2CLOUD/driftguard/actions/workflows/ci-web.yml/badge.svg)](https://github.com/UP2CLOUD/driftguard/actions/workflows/ci-web.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Live App & Zero-Login Playground:** https://driftguard-blue.vercel.app/playground

---

## Why DriftGuard?

AI coding agents (Antigravity, Claude Code, Cursor, Windsurf, Devin) ship infrastructure faster than humans can review — including `jsonencode` wildcard IAM policies, unpinned `pull_request_target` workflows, public Cloud SQL / RDS instances, and destructive state deletions.

| Layer | What DriftGuard Enforces |
|---|---|
| **HCL2 AST + Multi-Cloud Scanner** | **40 deterministic rules** across AWS, GCP, Azure, OpenTofu (`.tofu`), Kubernetes, GitHub Actions, and `IAC-PI-001` prompt-injection defense (`python-hcl2` AST + resilient fallback) |
| **Blast-Radius Graph & Autofix** | Transitive cross-resource dependency graph from `.tf`/`.tofu` and `plan.json`, plus deterministic `--fix` patches and GitHub PR `suggestion` blocks |
| **Built-In MCP Guardrail (`dg mcp`)** | Stdio JSON-RPC Model Context Protocol server so AI agents check security, blast radius, and `.driftguard.yml` gates *before* opening a PR |
| **Hallucination-Verified AI + Memory** | Grounded multi-LLM synthesis (`google-genai` Gemini, Anthropic Claude, OpenAI, or zero-key deterministic fallback) verified by `driftguard/ai/verifier.py`, enriched with 384-d `pgvector` incident recall |
| **EU & Enterprise Compliance** | Every finding deterministically maps to **DORA** (Art.9/11), **NIS2** (Art.21), and **ISO 27001:2022** (Annex A.5/A.8) |

---

## Adopt in Under 60 Seconds

### Option A — CLI & Autofix (`dg`)

```bash
pipx install driftguard-cli

# Scan Terraform/OpenTofu, Kubernetes, and GitHub Actions locally (zero API keys)
dg scan .

# Preview or apply deterministic autofixes
dg scan ./infra --fix --dry-run
dg scan ./infra --fix

# Score a Terraform / OpenTofu plan JSON
terraform show -json plan.out > plan.json
dg analyze plan.json --fail-on high
```

### Option B — 1-Line GitHub Action (`action.yml`)

```yaml
name: DriftGuard Gate
on: [pull_request]
permissions:
  contents: read
  security-events: write

jobs:
  driftguard:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683 # v4.2.2
      - uses: UP2CLOUD/driftguard@v1
        with:
          path: "."
          fail-on: "high"
          sarif-upload: "true"
```

### Option C — Wire Into Your AI Coding Agent (`dg mcp`)

Add `dg mcp` to `.cursor/mcp.json`, Claude Code (`claude mcp add driftguard -- dg mcp`), Antigravity `mcp_config.json`, or Windsurf:

```json
{
  "mcpServers": {
    "driftguard": {
      "command": "dg",
      "args": ["mcp"]
    }
  }
}
```

Exposed MCP tools:
- `driftguard_scan_path` — AST scan + compliance controls + blast radius + unified autofix patches
- `driftguard_analyze_plan` — `plan.json` 0–100 risk score + destructive blast-radius roots
- `driftguard_explain_rule` — Rule rationale, DORA/NIS2/ISO 27001 citations, and secure HCL/YAML pattern
- `driftguard_check_policy` — Evaluates `.driftguard.yml` gates (`fail_on`, `max_blast_radius`, `max_monthly_cost_delta`)

---

## Policy-as-Code (`.driftguard.yml`)

Drop `.driftguard.yml` in your repository root to enforce team-wide guardrails across CLI, MCP, CI, and PR reviews:

```yaml
fail_on: high
max_blast_radius: 40
max_monthly_cost_delta: 250
compliance_frameworks:
  - DORA
  - NIS2
  - ISO27001
ignore_paths:
  - "examples/**"
  - "tests/fixtures/**"
disable_rules: []
severity_overrides:
  TF011: info
```

---

## Self-Hosted Quickstart (100% Keyless Offline Boot)

DriftGuard boots cleanly with **zero paid third-party API keys** (`GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `STRIPE_API_KEY`, and `GITHUB_APP_PRIVATE_KEY` are all optional):

```bash
git clone https://github.com/UP2CLOUD/driftguard.git
cd driftguard
cp .env.example .env
docker compose up -d
```

Services started (`postgres:16-pgvector`, `redis:7`, `api`, `worker`, `web`):
- **Web App & Live Playground:** http://localhost:3000/playground
- **API & OpenAPI Docs:** http://localhost:8000/docs
- **Health Check:** http://localhost:8000/api/v1/health

---

## Rule Catalog (40 Deterministic Rules)

Full interactive catalog with remediation snippets: `/docs/rules` (`dg rules`).

- **Terraform & OpenTofu (`TF001`–`TF021` — 21 rules):**
  - *AWS:* `TF001` IAM `Resource: "*"` (JSON/heredoc/`jsonencode` AST/`policy_document`), `TF002` S3 missing cross-file PublicAccessBlock, `TF003` `force_destroy`, `TF004` RDS `skip_final_snapshot`, `TF005` RDS missing `deletion_protection`, `TF006` hardcoded secrets, `TF007` SG open to `0.0.0.0/0` or `::/0`, `TF008` KMS deletion window <7d, `TF009` missing `required_providers`, `TF010` unencrypted EBS, `TF011` Lambda unreserved concurrency, `TF012` IAM `Action: "*"`, `TF013` S3 public ACL, `TF014` RDS `publicly_accessible`, `TF015` Secrets Manager missing rotation.
  - *GCP:* `TF016` GCS IAM `allUsers`/`allAuthenticatedUsers`, `TF017` `google_compute_firewall` ingress `0.0.0.0/0`, `TF018` Cloud SQL public IPv4 without SSL.
  - *Azure:* `TF019` `azurerm_storage_account` public blobs, `TF020` `azurerm_network_security_rule` unrestricted inbound.
  - *Supply Chain:* `TF021` unpinned / mutable Git module ref.
- **Kubernetes (`K8S001`–`K8S010` — 10 rules):** Privileged containers, missing CPU/memory limits, `hostPID`/`hostIPC`/`hostNetwork`, root UID, `allowPrivilegeEscalation`, `:latest` tags, missing `readinessProbe`, `hostPath` mounts, writable rootfs, `automountServiceAccountToken`.
- **GitHub Actions (`GHA001`–`GHA008` — 8 rules):** Unpinned third-party actions, `ACTIONS_ALLOW_UNSECURE_COMMANDS`, `${{ github.event.* }}` script injection, missing `permissions:`, `pull_request_target` untrusted checkout, plaintext workflow secrets, `curl | bash`, excessive `write-all` permissions.
- **Adversarial AI Safety (`IAC-PI-001` — 1 rule):** Prompt-injection directives embedded in IaC comments, descriptions, or tags.

---

## Monorepo Architecture

```text
apps/
  api/                    FastAPI backend (Python 3.12, SQLAlchemy 2, Alembic, pgvector)
    driftguard/
      ai/                 Multi-LLM router (google-genai, Claude, OpenAI) + Grounding Verifier
      api/v1/             REST, WebSocket, Prometheus & stateless Playground endpoints
      compliance/         DORA, NIS2 & ISO 27001 control mappings
      services/scanner/   Canonical AST + static scanner, blast-radius graph & autofix engine
  cli/                    `driftguard-cli` (`dg` + `dg mcp` stdio server, byte-identical scanner)
  web/                    Next.js 15 App Router ("Zero-Noise Terminal" UI, 1,344 keys × 6 locales)
infra/
  terraform/              Cloud Run, GKE, CloudNativePG, Redis HA & least-privilege IAM modules
  k8s/ & helm/            Self-hosted Kubernetes manifests & Helm chart
action.yml                Root composite GitHub Action (`uses: UP2CLOUD/driftguard@v1`)
```

---

## Verification & Contributing

```bash
# 1. API lint, formatting, unit tests & 36-case adversarial eval suite
cd apps/api && uv run ruff check . && uv run ruff format --check .
cd apps/api && uv run pytest tests/ -q --ignore=tests/eval && uv run pytest tests/eval -q

# 2. CLI + MCP tests & wheel build
cd apps/cli && uv run ruff check . && uv run pytest tests/ -q && uv build

# 3. Web 6-locale parity, TypeScript, multi-tenant ownership checks & production build
cd apps/web && pnpm validate-i18n && npx tsc --noEmit && pnpm lint && node --test scripts/test-*.mjs && pnpm build
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), and [CHANGELOG.md](CHANGELOG.md).

---

## License

MIT © 2026 UP2CLOUD — see [LICENSE](LICENSE).

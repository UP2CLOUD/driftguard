# Changelog

All notable changes to **DriftGuard** are documented in this file.

## [1.0.0] — 2026-12-05

### Highlights — Public World Launch
- **Agent-Native Runtime Safety (`dg mcp`):** Built-in Model Context Protocol server over stdio (`driftguard_scan_path`, `driftguard_analyze_plan`, `driftguard_explain_rule`, `driftguard_check_policy`) for Antigravity, Cursor, Claude Code, and Windsurf.
- **True `python-hcl2` AST + 40 Multi-Cloud Rules:** Unified scanner core across API and CLI (`MIT` license, SHA-256 byte-parity verified in CI) supporting Terraform & OpenTofu (`.tf`/`.tofu`) across AWS, GCP (`TF016`–`TF018`), Azure (`TF019`–`TF020`), module supply-chain pinning (`TF021`), Kubernetes (`K8S001`–`K8S010`), GitHub Actions (`GHA001`–`GHA008`), and Adversarial IaC Prompt-Injection Defense (`IAC-PI-001`).
- **Transitive Cross-Resource Blast-Radius Graph:** Deterministic dependency graph across `.tf` resources and `terraform show -json` plans calculating cascading downstream impact.
- **Deterministic Autofix (`dg scan --fix`) & GitHub PR Suggestions:** Line-exact remediation patches in the CLI (`--fix` / `--dry-run`) and one-click GitHub PR `suggestion` blocks.
- **1-Line Composite GitHub Action (`action.yml`):** Zero-signup CI gate (`uses: UP2CLOUD/driftguard@v1`) with `$GITHUB_STEP_SUMMARY` tables and SARIF v2.1.0 Code Scanning integration.
- **Zero-Login Interactive Web Playground (`/playground`):** Browser-native AST & policy workbench with 5 real-world AI-agent disaster scenarios, live `--fix` remediation, blast-radius inspector, and shareable scenario URLs.
- **Grounded Multi-LLM Router & Fixed Semantic Memory:** Upgraded to `google-genai` (modern Gemini models + 384-d embeddings), fixed Voyage AI authentication, added semantic offline feature-hashing recall, added post-generation `GroundingVerifier`, and expanded the golden evaluation suite to **36 cases**.
- **Multi-Tenant RBAC, Archive & CSP Hardening:** Strict cross-tenant ownership verification across all FastAPI and Next.js routes, Stripe webhook event-ID idempotency, symlink/tarbomb upload guards, unified rate limiting, WCAG 2.1 AA accessibility polish, and 100% 6-locale parity (`en`, `pt-BR`, `es`, `zh`, `hi`, `ar` RTL).

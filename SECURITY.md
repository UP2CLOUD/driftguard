# Security Policy

## Supported Versions

| Version | Supported |
|---|---|
| `1.0.x` | Yes |
| `< 1.0` | No |

## Reporting a Vulnerability

Please **do not** open public GitHub issues for suspected security vulnerabilities.

Email **[security@up2cloud.tech](mailto:security@up2cloud.tech)** (or use [GitHub Private Vulnerability Reporting](https://github.com/UP2CLOUD/driftguard/security/advisories/new)) with:

1. Affected component (`apps/api`, `apps/cli` / `dg mcp`, `apps/web`, or `infra/`)
2. Reproduction steps or proof-of-concept payload
3. Potential impact (multi-tenant isolation, RCE, SSRF, prompt-injection bypass, etc.)

We acknowledge reports within **48 hours** and aim to ship verified patches within **7 days** for critical/high issues.

## Core Security Architecture Invariants

- **Deterministic Grounding:** LLM narratives are post-verified by `driftguard.ai.verifier` so hallucinated rules, unverified resource addresses, or prompt-injection clean-verdict hijacks (`IAC-PI-001`) cannot bypass static/AST gates.
- **Tenant Ownership Isolation:** Every org, installation, repository, scan, incident, policy, and billing endpoint enforces strict membership and HMAC/RBAC scoping.
- **Zero-Credential Offline Core:** `driftguard-cli` (`dg` and `dg mcp`) runs 100% locally with zero network egress and zero cloud credentials.
- **Archive & Webhook Hardening:** Manual `.tar.gz` uploads enforce strict member-count, size, path-traversal, and symlink/FIFO blocks; GitHub and Stripe webhooks enforce cryptographic signature verification and replay idempotency.

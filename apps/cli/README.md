# DriftGuard CLI & MCP Server (`dg`)

**Deterministic HCL2 AST security scanner, blast-radius analyzer, autofixer, and Model Context Protocol (MCP) guardrail for Terraform, OpenTofu, Kubernetes, and GitHub Actions.**

`dg` runs **100% offline** with zero external API calls, zero LLM requirement, and zero cloud credentials.

## Key Capabilities

- **40 built-in rules** across AWS, GCP, Azure, OpenTofu/Terraform (`TF001`–`TF021`), Kubernetes (`K8S001`–`K8S010`), GitHub Actions (`GHA001`–`GHA008`), and Adversarial IaC Prompt-Injection Defense (`IAC-PI-001`)
- **Real `python-hcl2` AST engine** — catches `jsonencode({...})` IAM wildcards, list CIDRs, module pinning, and cross-file S3 public access blocks
- **Transitive Blast-Radius Graph** — calculates downstream dependent impact across `.tf`, `.tofu`, and `plan.json`
- **Deterministic Autofix (`dg scan --fix`)** — generates unified diff previews (`--dry-run`) or patches files directly
- **Built-in MCP Server (`dg mcp`)** — wires runtime safety directly into Cursor, Claude Code, Antigravity, and Windsurf *before* an agent opens a PR
- **Policy-as-Code (`.driftguard.yml`)** — path ignores, rule overrides, compliance filters (`DORA`, `NIS2`, `ISO27001`), and `max_blast_radius` gates

---

## Installation

```bash
pipx install driftguard-cli
# or from source:
cd apps/cli && uv tool install .
```

---

## Quickstart

```bash
# Scan Terraform, OpenTofu (.tofu), Kubernetes YAML, and GitHub Actions
dg scan .

# Preview deterministic autofix patches without writing to disk
dg scan ./infra --fix --dry-run

# Apply autofixes in place
dg scan ./infra --fix

# Output JSON (with blast_radius + DORA/NIS2/ISO compliance) or SARIF v2.1.0
dg scan ./infra -o json
dg scan ./infra -o sarif > results.sarif

# Analyze a Terraform/OpenTofu JSON plan
terraform show -json plan.out > plan.json
dg analyze plan.json --fail-on high -v

# List all 40 rules
dg rules
```

---

## Agent Runtime Safety (`dg mcp`)

Add DriftGuard as an MCP server so autonomous coding agents validate infrastructure changes **before** committing:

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

### Exposed MCP Tools
| Tool | Purpose |
|---|---|
| `driftguard_scan_path` | AST scan of directory or inline `files` map with blast radius, compliance refs, and `autofix_patch` |
| `driftguard_analyze_plan` | Deterministic 0–100 risk score and dependency blast radius for `plan.json` |
| `driftguard_explain_rule` | Full remediation guide, DORA/NIS2/ISO 27001 citations, and secure HCL/YAML snippet |
| `driftguard_check_policy` | Evaluates `.driftguard.yml` gates (`fail_on`, `max_blast_radius`, `max_monthly_cost_delta`) |

---

## 1-Line GitHub Action

```yaml
- uses: UP2CLOUD/driftguard@v1
  with:
    path: ./infra
    fail-on: high
    sarif-upload: "true"
```

---

## Policy-as-Code (`.driftguard.yml`)

```yaml
ignore_paths:
  - "examples/**"
  - "tests/fixtures/**"
disable_rules:
  - TF011
severity_overrides:
  TF009: info
fail_on: high
compliance_frameworks:
  - DORA
  - NIS2
  - ISO27001
max_blast_radius: 65
max_monthly_cost_delta: 250
```

---

## License

MIT — see [LICENSE](../../LICENSE).

import type { Metadata } from "next";
import Link from "next/link";
import { MarketingPageShell } from "@/components/MarketingPageShell";
import { jsonLdBreadcrumb, localizedPageMeta } from "@/lib/seo";
import { getUserPreferences } from "@/lib/preferences/server";
import { type Locale } from "@/i18n/config";

export async function generateMetadata(): Promise<Metadata> {
  const prefs = await getUserPreferences();
  const locale = prefs.locale as Locale;
  return localizedPageMeta({
    path: "/docs/cli",
    locale,
    title: "DriftGuard CLI & GitHub Action — Documentation",
    description:
      "Install driftguard-cli (dg) for offline HCL2 AST scanning, deterministic autofix, Terraform plan risk scoring, SARIF Code Scanning export, and 1-line GitHub Action gating.",
  });
}

const INSTALL_SNIPPET = `# Install standalone CLI (Python 3.10+, zero cloud credentials required)
pipx install driftguard-cli

# Scan Terraform (.tf/.tofu), Kubernetes YAML, and GitHub Actions
dg scan ./infra -v

# Preview deterministic autofixes, then apply in place
dg scan ./infra --fix --dry-run
dg scan ./infra --fix`;

const PLAN_SNIPPET = `terraform plan -out=tfplan.bin
terraform show -json tfplan.bin > plan.json
dg analyze plan.json --fail-on high -v`;

const ACTION_SNIPPET = `name: DriftGuard IaC Safety
on: [pull_request]

permissions:
  contents: read
  security-events: write

jobs:
  driftguard:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683 # v4
      - uses: UP2CLOUD/driftguard@v1
        with:
          path: ./infra
          fail-on: high
          sarif-upload: "true"`;

const POLICY_YAML_SNIPPET = `# .driftguard.yml
ignore_paths:
  - "examples/**"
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
max_monthly_cost_delta: 250`;

export default async function CliDocsPage() {
  return (
    <MarketingPageShell
      jsonLd={jsonLdBreadcrumb([
        { name: "Home", path: "/" },
        { name: "Docs", path: "/docs" },
        { name: "CLI & GitHub Action", path: "/docs/cli" },
      ])}
      eyebrow="OPEN-SOURCE CORE · MIT"
      title="DriftGuard CLI (`dg`) & 1-Line GitHub Action"
      subtitle="Run deterministic HCL2 AST security checks, transitive blast-radius analysis, and 1-click autofix locally or in any CI pipeline—100% offline."
      narrow
    >
      <div className="space-y-10">
        <section className="space-y-3">
          <div className="dg-label">01 · QUICKSTART & AUTOFIX</div>
          <h2 className="text-[18px] font-semibold text-[color:var(--dg-fg)]">Install and scan in 15 seconds</h2>
          <p className="text-[14px] text-[color:var(--dg-fg-muted)]">
            <code className="font-mono text-[12px] text-[color:var(--dg-fg)]">driftguard-cli</code> ships all 40 AWS,
            GCP, Azure, OpenTofu, Kubernetes, GitHub Actions, and adversarial prompt-injection rules with zero network calls.
          </p>
          <pre className="overflow-x-auto rounded border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-surface)] p-4 font-mono text-[12px] text-[color:var(--dg-fg)]">
            {INSTALL_SNIPPET}
          </pre>
        </section>

        <section className="space-y-3">
          <div className="dg-label">02 · TERRAFORM & OPENTOFU PLAN RISK</div>
          <h2 className="text-[18px] font-semibold text-[color:var(--dg-fg)]">Deterministic 0–100 plan scoring & blast radius</h2>
          <p className="text-[14px] text-[color:var(--dg-fg-muted)]">
            Evaluate <code className="font-mono text-[12px] text-[color:var(--dg-fg)]">terraform show -json</code> output
            for destructive replacements, sensitive attribute mutations, and downstream resource dependencies.
          </p>
          <pre className="overflow-x-auto rounded border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-surface)] p-4 font-mono text-[12px] text-[color:var(--dg-fg)]">
            {PLAN_SNIPPET}
          </pre>
        </section>

        <section className="space-y-3">
          <div className="dg-label">03 · CI/CD INTEGRATION</div>
          <h2 className="text-[18px] font-semibold text-[color:var(--dg-fg)]">1-Line Composite GitHub Action</h2>
          <p className="text-[14px] text-[color:var(--dg-fg-muted)]">
            Posts a structured risk + compliance summary directly to{" "}
            <code className="font-mono text-[12px] text-[color:var(--dg-fg)]">$GITHUB_STEP_SUMMARY</code> and optionally
            uploads SARIF v2.1.0 findings to GitHub Code Scanning.
          </p>
          <pre className="overflow-x-auto rounded border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-surface)] p-4 font-mono text-[12px] text-[color:var(--dg-fg)]">
            {ACTION_SNIPPET}
          </pre>
        </section>

        <section className="space-y-3">
          <div className="dg-label">04 · POLICY-AS-CODE</div>
          <h2 className="text-[18px] font-semibold text-[color:var(--dg-fg)]">Repo-level `.driftguard.yml` configuration</h2>
          <pre className="overflow-x-auto rounded border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-surface)] p-4 font-mono text-[12px] text-[color:var(--dg-fg)]">
            {POLICY_YAML_SNIPPET}
          </pre>
        </section>

        <div className="rounded-md border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-surface)] p-5 flex items-center justify-between gap-4 flex-wrap">
          <span className="text-[14px] text-[color:var(--dg-fg-muted)]">
            Want AI coding agents to run these checks automatically before committing?
          </span>
          <div className="flex items-center gap-3">
            <Link href="/docs/rules" className="dg-button dg-button-ghost text-[12px]">
              Browse 40 Rules
            </Link>
            <Link href="/docs/mcp" className="dg-button dg-button-primary text-[12px]">
              Configure `dg mcp` →
            </Link>
          </div>
        </div>
      </div>
    </MarketingPageShell>
  );
}

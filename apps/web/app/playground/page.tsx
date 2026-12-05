import type { Metadata } from "next";
import Link from "next/link";
import { MarketingPageShell } from "@/components/MarketingPageShell";
import { PlaygroundWorkbench } from "@/components/PlaygroundWorkbench";
import { localizedPageMeta } from "@/lib/seo";
import { getUserPreferences } from "@/lib/preferences/server";
import { type Locale } from "@/i18n/config";

export async function generateMetadata(): Promise<Metadata> {
  const prefs = await getUserPreferences();
  const locale = prefs.locale as Locale;
  return localizedPageMeta({
    path: "/playground",
    locale,
    title: "Live IaC Safety Playground — DriftGuard",
    description:
      "Paste Terraform, OpenTofu, Kubernetes YAML, or GitHub Actions workflows and run DriftGuard's deterministic HCL2 AST scanner, blast-radius graph, and 1-click autofix in your browser.",
  });
}

export default async function PlaygroundPage() {
  return (
    <MarketingPageShell
      eyebrow="LIVE SANDBOX · ZERO LOGIN"
      title="Test DriftGuard on real IaC in under 10 seconds"
      subtitle="Select an AI-agent incident scenario or paste your own Terraform (.tf/.tofu), Kubernetes YAML, or GitHub Actions workflow. Inspect deterministic AST findings, transitive blast radius, DORA/NIS2/ISO 27001 controls, and 1-click autofixes."
    >
      <PlaygroundWorkbench />

      <div className="mt-12 grid gap-4 md:grid-cols-3">
        <div className="rounded-md border border-[color:var(--dg-border)] bg-[color:var(--dg-surface)] p-5">
          <div className="dg-label mb-2">01 · CLI & AUTOFIX</div>
          <p className="text-[14px] text-[color:var(--dg-fg-muted)] mb-3">
            Run the exact same 40-rule offline AST engine locally or in pre-commit hooks.
          </p>
          <pre className="rounded border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-canvas)] p-3 font-mono text-[11px] text-[color:var(--dg-fg)] overflow-x-auto">
            pipx install driftguard-cli{"\n"}dg scan ./infra --fix --dry-run
          </pre>
        </div>

        <div className="rounded-md border border-[color:var(--dg-border)] bg-[color:var(--dg-surface)] p-5">
          <div className="dg-label mb-2">02 · CODING AGENT MCP</div>
          <p className="text-[14px] text-[color:var(--dg-fg-muted)] mb-3">
            Wire <code className="font-mono text-[12px] text-[color:var(--dg-fg)]">dg mcp</code> into Cursor, Claude Code, or Antigravity so agents self-check before opening PRs.
          </p>
          <Link href="/docs/mcp" className="font-mono text-[11px] uppercase tracking-wider text-[color:var(--dg-electric-bright)] hover:underline">
            Read MCP setup guide →
          </Link>
        </div>

        <div className="rounded-md border border-[color:var(--dg-border)] bg-[color:var(--dg-surface)] p-5">
          <div className="dg-label mb-2">03 · 1-LINE GITHUB ACTION</div>
          <p className="text-[14px] text-[color:var(--dg-fg-muted)] mb-3">
            Gate pull requests with SARIF Code Scanning upload and Markdown PR summaries.
          </p>
          <pre className="rounded border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-canvas)] p-3 font-mono text-[11px] text-[color:var(--dg-fg)] overflow-x-auto">
            - uses: UP2CLOUD/driftguard@v1{"\n"}  with:{"\n"}    fail-on: high
          </pre>
        </div>
      </div>
    </MarketingPageShell>
  );
}

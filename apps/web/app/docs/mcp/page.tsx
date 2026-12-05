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
    path: "/docs/mcp",
    locale,
    title: "Agent MCP Server (`dg mcp`) — DriftGuard Documentation",
    description:
      "Connect DriftGuard's Model Context Protocol (MCP) server to Antigravity, Cursor, Claude Code, and Windsurf so AI agents self-check Terraform, Kubernetes, and GitHub Actions at authoring time.",
  });
}

const MCP_CONFIG = `{
  "mcpServers": {
    "driftguard": {
      "command": "dg",
      "args": ["mcp"]
    }
  }
}`;

const CLAUDE_CODE_CMD = `pipx install driftguard-cli
claude mcp add driftguard -- dg mcp`;

const TOOLS = [
  {
    name: "driftguard_scan_path",
    desc: "Scans a workspace directory or inline unsaved file buffer via python-hcl2 AST, returning 0–100 risk score, gate verdict, blast-radius graph, DORA/NIS2/ISO 27001 citations, and unified diff autofix patches.",
  },
  {
    name: "driftguard_analyze_plan",
    desc: "Evaluates a `terraform show -json` plan payload for destructive deletions, sensitive attribute changes, and downstream dependency impact.",
  },
  {
    name: "driftguard_explain_rule",
    desc: "Returns exact regulatory rationale and secure HCL/YAML remediation code for any rule (`TF001`–`TF021`, `K8S001`–`K8S010`, `GHA001`–`GHA008`, `IAC-PI-001`).",
  },
  {
    name: "driftguard_check_policy",
    desc: "Verifies `.driftguard.yml` gates (`fail_on`, `max_blast_radius`, `max_monthly_cost_delta`) before an agent commits or opens a pull request.",
  },
];

export default async function McpDocsPage() {
  return (
    <MarketingPageShell
      jsonLd={jsonLdBreadcrumb([
        { name: "Home", path: "/" },
        { name: "Docs", path: "/docs" },
        { name: "MCP Server", path: "/docs/mcp" },
      ])}
      eyebrow="PRE-PR AGENT GUARDRAILS"
      title="Model Context Protocol Server (`dg mcp`)"
      subtitle="Shift safety left into the AI agent loop. Give Antigravity, Cursor, Claude Code, and Windsurf deterministic AST feedback before a dangerous Terraform change ever reaches GitHub."
      narrow
    >
      <div className="space-y-10">
        <section className="space-y-3">
          <div className="dg-label">01 · CONFIGURE YOUR IDE OR AGENT</div>
          <h2 className="text-[18px] font-semibold text-[color:var(--dg-fg)]">
            Antigravity, Cursor & Windsurf (`mcp_config.json` / `.cursor/mcp.json`)
          </h2>
          <pre className="overflow-x-auto rounded border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-surface)] p-4 font-mono text-[12px] text-[color:var(--dg-fg)]">
            {MCP_CONFIG}
          </pre>
          <h3 className="pt-2 text-[15px] font-medium text-[color:var(--dg-fg)]">Claude Code CLI</h3>
          <pre className="overflow-x-auto rounded border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-surface)] p-4 font-mono text-[12px] text-[color:var(--dg-fg)]">
            {CLAUDE_CODE_CMD}
          </pre>
        </section>

        <section className="space-y-4">
          <div className="dg-label">02 · EXPOSED MCP TOOLS</div>
          <div className="divide-y divide-[color:var(--dg-border)] rounded-md border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-surface)]">
            {TOOLS.map((tool) => (
              <div key={tool.name} className="p-4 space-y-1.5">
                <code className="font-mono text-[12px] text-[color:var(--dg-electric-bright)]">{tool.name}</code>
                <p className="text-[14px] text-[color:var(--dg-fg-muted)]">{tool.desc}</p>
              </div>
            ))}
          </div>
        </section>

        <div className="rounded-md border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-surface)] p-5 flex items-center justify-between gap-4 flex-wrap">
          <span className="text-[14px] text-[color:var(--dg-fg-muted)]">
            Test the exact AST & autofix engine in your browser right now.
          </span>
          <Link href="/playground" className="dg-button dg-button-primary text-[12px]">
            Open Live Playground →
          </Link>
        </div>
      </div>
    </MarketingPageShell>
  );
}

"use client";

import { useMemo, useState } from "react";
import { PLAYGROUND_RULES_CATALOG } from "@/lib/playground-engine";

const SEV_STYLE: Record<string, string> = {
  critical: "bg-[color:var(--dg-severity-critical)] text-white",
  high: "bg-[color:var(--dg-severity-high)] text-white",
  medium: "bg-[color:var(--dg-severity-medium)] text-[color:var(--dg-canvas)]",
  low: "bg-[color:var(--dg-surface-overlay)] text-[color:var(--dg-fg-muted)] border border-[color:var(--dg-border-strong)]",
};

export function RulesCatalogClient() {
  const [query, setQuery] = useState("");
  const [cat, setCat] = useState<string>("all");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return PLAYGROUND_RULES_CATALOG.filter((r) => {
      if (cat !== "all" && r.category !== cat) return false;
      if (!q) return true;
      return (
        r.id.toLowerCase().includes(q) ||
        r.title.toLowerCase().includes(q) ||
        r.cloud.toLowerCase().includes(q) ||
        r.compliance.some((c) => c.toLowerCase().includes(q))
      );
    });
  }, [query, cat]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Filter by rule ID (TF014), cloud (AWS/GCP/Azure), or framework (DORA)…"
          aria-label="Search security rules"
          className="flex-1 rounded border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-surface)] px-3.5 py-2 font-mono text-[12px] text-[color:var(--dg-fg)] focus:border-[color:var(--dg-electric)] focus:outline-none"
        />
        <div className="flex items-center gap-1 rounded border border-[color:var(--dg-border)] bg-[color:var(--dg-surface)] p-1 overflow-x-auto">
          {[
            ["all", "All (40)"],
            ["terraform", "Terraform (21)"],
            ["kubernetes", "K8s (10)"],
            ["github_actions", "Actions (8)"],
            ["prompt_injection", "AI Guard (1)"],
          ].map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setCat(key)}
              className={`shrink-0 rounded px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider transition ${
                cat === key
                  ? "bg-[color:var(--dg-surface-raised)] text-[color:var(--dg-fg)] border border-[color:var(--dg-electric)]/40"
                  : "text-[color:var(--dg-fg-subtle)] hover:text-[color:var(--dg-fg)]"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <div className="space-y-3">
        {filtered.map((rule) => (
          <article
            key={rule.id}
            id={rule.id}
            className="scroll-mt-28 rounded-md border border-[color:var(--dg-border)] bg-[color:var(--dg-surface)] p-5 space-y-3"
          >
            <div className="flex items-center justify-between gap-3 flex-wrap">
              <div className="flex items-center gap-2.5">
                <a
                  href={`#${rule.id}`}
                  className="font-mono text-[13px] font-semibold uppercase tracking-wider text-[color:var(--dg-electric-bright)] hover:underline"
                >
                  {rule.id}
                </a>
                <span
                  className={`rounded-sm px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider ${SEV_STYLE[rule.severity]}`}
                >
                  {rule.severity}
                </span>
                <span className="rounded border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-canvas)] px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-[color:var(--dg-fg-muted)]">
                  {rule.cloud}
                </span>
              </div>
              <div className="flex items-center gap-1.5 flex-wrap">
                {rule.compliance.map((c) => (
                  <span
                    key={c}
                    className="rounded border border-[color:var(--dg-border)] bg-[color:var(--dg-canvas)] px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-[color:var(--dg-fg-subtle)]"
                  >
                    {c}
                  </span>
                ))}
              </div>
            </div>

            <h2 className="text-[16px] font-semibold text-[color:var(--dg-fg)]">{rule.title}</h2>
            <p className="text-[14px] text-[color:var(--dg-fg-muted)]">{rule.remediation}</p>
            <pre className="overflow-x-auto rounded border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-canvas)] p-3 font-mono text-[12px] text-[color:var(--dg-fg)]">
              {rule.secure_example}
            </pre>
          </article>
        ))}
      </div>
    </div>
  );
}

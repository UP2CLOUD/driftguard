"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  PLAYGROUND_SCENARIOS,
  applyPlaygroundAutofix,
  runLocalPlaygroundScan,
  type PlaygroundScanResponse,
} from "@/lib/playground-engine";

const SEV_BADGE: Record<string, string> = {
  critical: "bg-[color:var(--dg-severity-critical)] text-white",
  high: "bg-[color:var(--dg-severity-high)] text-white",
  medium: "bg-[color:var(--dg-severity-medium)] text-[color:var(--dg-canvas)]",
  low: "bg-[color:var(--dg-surface-overlay)] text-[color:var(--dg-fg-muted)] border border-[color:var(--dg-border-strong)]",
};

export function PlaygroundWorkbench({
  initialScenarioId,
  compact = false,
}: {
  initialScenarioId?: string;
  compact?: boolean;
}) {
  const startScenario =
    PLAYGROUND_SCENARIOS.find((s) => s.id === initialScenarioId) ?? PLAYGROUND_SCENARIOS[0];

  const [scenarioId, setScenarioId] = useState(startScenario.id);
  const [filename, setFilename] = useState(startScenario.filename);
  const [code, setCode] = useState(startScenario.code);
  const [tab, setTab] = useState<"findings" | "blast" | "compliance">("findings");
  const [scanning, setScanning] = useState(false);
  const [copied, setCopied] = useState(false);
  const [autofixCount, setAutofixCount] = useState<number | null>(null);
  const [result, setResult] = useState<PlaygroundScanResponse>(() =>
    runLocalPlaygroundScan({ [startScenario.filename]: startScenario.code }),
  );

  const activeScenario = useMemo(
    () => PLAYGROUND_SCENARIOS.find((s) => s.id === scenarioId) ?? PLAYGROUND_SCENARIOS[0],
    [scenarioId],
  );

  const executeScan = useCallback(async (targetFile: string, targetCode: string) => {
    setScanning(true);
    try {
      const res = await fetch("/api/playground", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ files: { [targetFile]: targetCode } }),
      });
      if (res.ok) {
        setResult((await res.json()) as PlaygroundScanResponse);
        return;
      }
    } catch {
      // Fall back to deterministic client mirror
    } finally {
      setScanning(false);
    }
    setResult(runLocalPlaygroundScan({ [targetFile]: targetCode }));
  }, []);

  // Hydrate scenario from ?scenario= query parameter on mount
  useEffect(() => {
    if (typeof window === "undefined") return;
    const q = new URLSearchParams(window.location.search).get("scenario");
    const match = q ? PLAYGROUND_SCENARIOS.find((s) => s.id === q) : null;
    if (match && match.id !== scenarioId) {
      setScenarioId(match.id);
      setFilename(match.filename);
      setCode(match.code);
      setAutofixCount(null);
      void executeScan(match.filename, match.code);
    } else {
      void executeScan(startScenario.filename, startScenario.code);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function selectScenario(id: string) {
    const next = PLAYGROUND_SCENARIOS.find((s) => s.id === id);
    if (!next) return;
    setScenarioId(next.id);
    setFilename(next.filename);
    setCode(next.code);
    setAutofixCount(null);
    void executeScan(next.filename, next.code);
  }

  function handleAutofix() {
    const { patched, count } = applyPlaygroundAutofix(filename, code);
    setCode(patched);
    setAutofixCount(count);
    void executeScan(filename, patched);
  }

  function handleShareUrl() {
    if (typeof window === "undefined") return;
    const url = `${window.location.origin}/playground?scenario=${encodeURIComponent(scenarioId)}`;
    void navigator.clipboard?.writeText(url);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2000);
  }

  const allCompliance = useMemo(() => {
    const map = new Map<string, string[]>();
    for (const f of result.findings) {
      for (const ref of f.compliance || []) {
        const list = map.get(ref) ?? [];
        if (!list.includes(f.rule_id)) list.push(f.rule_id);
        map.set(ref, list);
      }
    }
    return [...map.entries()];
  }, [result.findings]);

  const gateStyle =
    result.gate === "blocked"
      ? "border-blocked/40 bg-blocked/10 text-blocked"
      : result.gate === "warned"
        ? "border-warned/40 bg-warned/10 text-warned"
        : "border-allowed/40 bg-allowed/10 text-allowed";

  return (
    <div className="space-y-4">
      {/* Scenario selector strip */}
      <div
        role="tablist"
        aria-label="Infrastructure disaster scenarios"
        className="flex items-center gap-2 overflow-x-auto pb-1 scrollbar-hide"
      >
        {PLAYGROUND_SCENARIOS.map((sc) => {
          const active = sc.id === scenarioId;
          return (
            <button
              key={sc.id}
              role="tab"
              aria-selected={active}
              onClick={() => selectScenario(sc.id)}
              className={`shrink-0 rounded border px-3 py-2 text-left transition ${
                active
                  ? "border-[color:var(--dg-electric)] bg-[color:var(--dg-surface-raised)] text-[color:var(--dg-fg)]"
                  : "border-[color:var(--dg-border)] bg-[color:var(--dg-surface)] text-[color:var(--dg-fg-muted)] hover:border-[color:var(--dg-border-bright)] hover:text-[color:var(--dg-fg)]"
              }`}
            >
              <div className="font-mono text-[10px] uppercase tracking-widest text-[color:var(--dg-electric-bright)]">
                {sc.badge}
              </div>
              <div className="mt-0.5 text-[13px] font-medium">{sc.title}</div>
            </button>
          );
        })}
      </div>

      {/* Main split workbench */}
      <div className="grid gap-4 lg:grid-cols-[1.08fr_1fr]">
        {/* Left pane: Terminal Code Buffer */}
        <div className="rounded-md border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-surface)] flex flex-col overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[color:var(--dg-border)] bg-[color:var(--dg-surface-raised)] px-3.5 py-2.5">
            <div className="flex items-center gap-2.5 min-w-0">
              <span className="h-2 w-2 rounded-full bg-[color:var(--dg-electric)]" aria-hidden="true" />
              <input
                value={filename}
                onChange={(e) => setFilename(e.target.value)}
                aria-label="IaC file path"
                className="bg-transparent font-mono text-[11px] uppercase tracking-wider text-[color:var(--dg-fg)] focus:outline-none focus:underline w-52 sm:w-64"
              />
              <span className="hidden sm:inline font-mono text-[10px] uppercase tracking-widest text-[color:var(--dg-fg-subtle)]">
                {activeScenario.agentOrigin}
              </span>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleAutofix}
                className="rounded border border-allowed/40 bg-allowed/10 px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-allowed hover:bg-allowed/20 transition"
              >
                dg scan --fix
              </button>
              <button
                type="button"
                onClick={() => void executeScan(filename, code)}
                disabled={scanning}
                className="rounded bg-[color:var(--dg-electric)] px-3 py-1 font-mono text-[10px] uppercase tracking-wider text-white hover:bg-[color:var(--dg-electric-bright)] disabled:opacity-50 transition"
              >
                {scanning ? "Scanning…" : "Run AST Scan"}
              </button>
            </div>
          </div>

          <textarea
            value={code}
            onChange={(e) => {
              setCode(e.target.value);
              setAutofixCount(null);
            }}
            onKeyDown={(e) => {
              if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
                e.preventDefault();
                void executeScan(filename, code);
              }
            }}
            spellCheck={false}
            aria-label="Terraform, OpenTofu, Kubernetes, or GitHub Actions code editor"
            rows={compact ? 16 : 21}
            className="w-full flex-1 resize-y bg-[color:var(--dg-canvas)] p-4 font-mono text-[12.5px] leading-relaxed text-[color:var(--dg-fg)] focus:outline-none"
          />

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[color:var(--dg-border)] bg-[color:var(--dg-surface)] px-3.5 py-2 font-mono text-[10px] uppercase tracking-wider text-[color:var(--dg-fg-subtle)]">
            <span>
              ⌘+ENTER TO SCAN · ENGINE: {result.engine === "python-hcl2-ast" ? "PYTHON-HCL2 AST" : "DETERMINISTIC AST"} · {result.duration_ms}MS
            </span>
            <div className="flex items-center gap-3">
              {autofixCount !== null && (
                <span className="text-allowed">
                  ✓ {autofixCount > 0 ? `${autofixCount} AUTOFIX PATCH(ES) APPLIED` : "ALREADY REMEDIATED"}
                </span>
              )}
              <button
                type="button"
                onClick={handleShareUrl}
                className="text-[color:var(--dg-electric-bright)] hover:underline"
              >
                {copied ? "✓ URL COPIED" : "SHARE SCENARIO"}
              </button>
            </div>
          </div>
        </div>

        {/* Right pane: Live Gate Verdict, Findings, Blast Radius & Compliance */}
        <div className="rounded-md border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-surface)] flex flex-col overflow-hidden">
          {/* Status header */}
          <div className="border-b border-[color:var(--dg-border)] bg-[color:var(--dg-surface-raised)] px-4 py-3 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span
                role="status"
                aria-label={`Policy gate ${result.gate}`}
                className={`rounded border px-2 py-0.5 font-mono text-[11px] font-medium uppercase tracking-widest ${gateStyle}`}
              >
                {result.gate === "blocked" ? "✗ BLOCKED" : result.gate === "warned" ? "⚠ WARNED" : "✓ ALLOWED"}
              </span>
              <span className="font-mono text-[13px] font-semibold tabular-nums text-[color:var(--dg-fg)]">
                RISK {result.risk_score}/100
              </span>
              {activeScenario.costDeltaLabel && (
                <span className="hidden xl:inline font-mono text-[10px] uppercase tracking-wider text-warned">
                  {activeScenario.costDeltaLabel}
                </span>
              )}
            </div>

            <div className="flex items-center gap-1 rounded border border-[color:var(--dg-border)] bg-[color:var(--dg-canvas)] p-0.5">
              {(
                [
                  ["findings", `Findings (${result.findings.length})`],
                  ["blast", `Blast Radius (${result.blast_radius.nodes.length})`],
                  ["compliance", `Compliance (${allCompliance.length})`],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setTab(key)}
                  className={`rounded px-2 py-1 font-mono text-[10px] uppercase tracking-wider transition ${
                    tab === key
                      ? "bg-[color:var(--dg-surface-raised)] text-[color:var(--dg-fg)]"
                      : "text-[color:var(--dg-fg-subtle)] hover:text-[color:var(--dg-fg)]"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {/* Institutional Memory Recall banner when scenario matches historical incident */}
          {activeScenario.memoryHit && result.findings.length > 0 && (
            <div className="border-b border-[color:var(--dg-border)] bg-[color:var(--dg-purple)]/10 px-4 py-2.5 flex items-start gap-2.5">
              <span className="mt-1 h-2 w-2 rounded-full bg-[color:var(--dg-purple)] shrink-0" aria-hidden="true" />
              <div className="text-[12px] text-[color:var(--dg-fg)]">
                <span className="font-mono text-[10px] uppercase tracking-widest text-[color:var(--dg-purple)] mr-2">
                  MEMORY RECALL · {activeScenario.memoryHit.similarity} MATCH ({activeScenario.memoryHit.repoPr})
                </span>
                <span className="text-[color:var(--dg-fg-muted)]">{activeScenario.memoryHit.note}</span>
              </div>
            </div>
          )}

          {/* Tab Body */}
          <div className="flex-1 divide-y divide-[color:var(--dg-border)] overflow-y-auto max-h-[430px]">
            {tab === "findings" && (
              <>
                {result.findings.length === 0 ? (
                  <div className="p-8 text-center">
                    <div className="font-mono text-[12px] uppercase tracking-widest text-allowed mb-1">
                      ✓ ZERO VIOLATIONS DETECTED
                    </div>
                    <p className="text-[14px] text-[color:var(--dg-fg-muted)]">
                      All 40 Terraform/OpenTofu, Kubernetes, GitHub Actions, and AI prompt-injection checks passed.
                    </p>
                  </div>
                ) : (
                  result.findings.map((f, idx) => (
                    <div key={`${f.rule_id}-${f.line}-${idx}`} className="p-3.5 space-y-1.5">
                      <div className="flex items-center justify-between gap-2 flex-wrap">
                        <div className="flex items-center gap-2">
                          <span
                            className={`rounded-sm px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider ${SEV_BADGE[f.severity] ?? SEV_BADGE.low}`}
                          >
                            {f.severity}
                          </span>
                          <Link
                            href={`/docs/rules#${f.rule_id}`}
                            className="font-mono text-[11px] uppercase tracking-wider text-[color:var(--dg-electric-bright)] hover:underline"
                          >
                            {f.rule_id}
                          </Link>
                          {f.resource && (
                            <code className="font-mono text-[11px] text-[color:var(--dg-fg)]">{f.resource}</code>
                          )}
                        </div>
                        <span className="font-mono text-[10px] uppercase text-[color:var(--dg-fg-subtle)]">
                          {f.file}
                          {f.line ? `:${f.line}` : ""}
                        </span>
                      </div>
                      <p className="text-[14px] text-[color:var(--dg-fg)]">{f.message}</p>
                      {f.suggestion && (
                        <p className="text-[13px] text-[color:var(--dg-fg-muted)]">Fix: {f.suggestion}</p>
                      )}
                      {f.compliance && f.compliance.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-0.5">
                          {f.compliance.map((c) => (
                            <span
                              key={c}
                              className="rounded border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-canvas)] px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-[color:var(--dg-fg-muted)]"
                            >
                              {c}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  ))
                )}
              </>
            )}

            {tab === "blast" && (
              <div className="p-4 space-y-3">
                <div className="flex items-center justify-between border-b border-[color:var(--dg-border)] pb-2.5">
                  <span className="font-mono text-[11px] uppercase tracking-wider text-[color:var(--dg-fg-muted)]">
                    BLAST SCORE: {result.blast_radius.blast_radius_score}/100
                  </span>
                  <span className="font-mono text-[11px] uppercase tracking-wider text-[color:var(--dg-fg-subtle)]">
                    IMPACTED DEPENDENTS: {result.blast_radius.affected_dependents}
                  </span>
                </div>
                {result.blast_radius.nodes.length === 0 ? (
                  <p className="text-[14px] text-[color:var(--dg-fg-muted)] py-4">
                    Add Terraform/OpenTofu resource blocks to inspect cross-resource dependency chains.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {result.blast_radius.nodes.map((node) => (
                      <div
                        key={node.id}
                        className="rounded border border-[color:var(--dg-border)] bg-[color:var(--dg-canvas)] px-3 py-2.5 flex items-center justify-between gap-3"
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span
                              aria-label={node.finding_count > 0 ? "Flagged root resource" : "Dependent resource"}
                              className={`h-2 w-2 rounded-full ${
                                node.finding_count > 0
                                  ? "bg-blocked"
                                  : node.is_critical_stateful
                                    ? "bg-warned"
                                    : "bg-allowed"
                              }`}
                            />
                            <code className="font-mono text-[11px] text-[color:var(--dg-fg)] truncate">{node.id}</code>
                          </div>
                          <div className="mt-0.5 font-mono text-[10px] uppercase tracking-wider text-[color:var(--dg-fg-subtle)]">
                            {node.is_critical_stateful ? "STATEFUL / SECURITY ROOT" : "WORKLOAD RESOURCE"}
                          </div>
                        </div>
                        <div className="text-right shrink-0 font-mono text-[10px] uppercase tracking-wider">
                          <div className="text-[color:var(--dg-fg)]">
                            {node.transitive_dependents} DOWNSTREAM
                          </div>
                          {node.finding_count > 0 && (
                            <div className="text-blocked">{node.finding_count} FINDING(S)</div>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {tab === "compliance" && (
              <div className="p-4 space-y-2.5">
                {allCompliance.length === 0 ? (
                  <p className="text-[14px] text-[color:var(--dg-fg-muted)] py-4">
                    ✓ Zero regulatory control violations mapped for the current code buffer.
                  </p>
                ) : (
                  allCompliance.map(([frameworkRef, rules]) => (
                    <div
                      key={frameworkRef}
                      className="rounded border border-[color:var(--dg-border)] bg-[color:var(--dg-canvas)] px-3.5 py-2.5 flex items-center justify-between gap-3"
                    >
                      <span className="font-mono text-[11px] uppercase tracking-wider text-[color:var(--dg-fg)]">
                        {frameworkRef}
                      </span>
                      <div className="flex items-center gap-1.5 flex-wrap justify-end">
                        {rules.map((rid) => (
                          <Link
                            key={rid}
                            href={`/docs/rules#${rid}`}
                            className="rounded bg-blocked/15 px-1.5 py-0.5 font-mono text-[10px] text-blocked hover:underline"
                          >
                            {rid}
                          </Link>
                        ))}
                      </div>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>

          {/* Footer CTA bar */}
          <div className="border-t border-[color:var(--dg-border)] bg-[color:var(--dg-surface-raised)] px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 font-mono text-[10px] uppercase tracking-wider">
            <span className="text-[color:var(--dg-fg-subtle)]">
              AGENT PRE-PR MCP: <code className="text-[color:var(--dg-fg)]">dg mcp</code> · CI:{" "}
              <code className="text-[color:var(--dg-fg)]">uses: UP2CLOUD/driftguard@v1</code>
            </span>
            <div className="flex items-center gap-3">
              <Link href="/docs/mcp" className="text-[color:var(--dg-electric-bright)] hover:underline">
                MCP SETUP →
              </Link>
              {compact && (
                <Link href="/playground" className="text-[color:var(--dg-fg)] hover:underline">
                  FULL PLAYGROUND →
                </Link>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

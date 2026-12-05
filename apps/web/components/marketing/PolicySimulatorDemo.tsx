"use client";

import Link from "next/link";
import { PlaygroundWorkbench } from "@/components/PlaygroundWorkbench";

export function PolicySimulatorDemo() {
  return (
    <div className="w-full max-w-[1320px] mx-auto px-6 py-24">
      <div className="mb-10 flex flex-col lg:flex-row lg:items-end lg:justify-between gap-6">
        <div>
          <h2 className="font-mono text-[11px] uppercase tracking-widest text-[color:var(--dg-electric-bright)] mb-3">
            LIVE INTERACTIVE AST SANDBOX · ZERO SIGNUP
          </h2>
          <h3 className="text-3xl sm:text-4xl font-semibold tracking-tight text-[color:var(--dg-fg)] mb-3">
            Paste Terraform, K8s, or Actions. Watch the gate fire in milliseconds.
          </h3>
          <p className="text-[15px] text-[color:var(--dg-fg-muted)] max-w-2xl">
            Switch between real autonomous-agent failure modes—or edit the code directly—to test{" "}
            <span className="font-mono text-[12px] text-[color:var(--dg-fg)]">python-hcl2</span> AST analysis,
            cross-resource blast radius, institutional memory recall, and deterministic{" "}
            <span className="font-mono text-[12px] text-[color:var(--dg-fg)]">--fix</span> remediation.
          </p>
        </div>
        <div className="flex items-center gap-3 shrink-0">
          <Link
            href="/playground"
            className="rounded border border-[color:var(--dg-border-strong)] bg-[color:var(--dg-surface-raised)] px-4 py-2.5 font-mono text-[11px] uppercase tracking-widest text-[color:var(--dg-fg)] hover:border-[color:var(--dg-electric)] transition"
          >
            Open Full Playground →
          </Link>
        </div>
      </div>

      <PlaygroundWorkbench compact />
    </div>
  );
}

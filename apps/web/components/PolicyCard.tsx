"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useT } from "@/components/I18nProvider";

const TYPE_STYLE: Record<string, string> = {
  block: "text-blocked border-blocked/30 bg-blocked/5",
  warn: "text-warned border-warned/30 bg-warned/5",
  alert: "text-[color:var(--dg-electric-bright)] border-[color:var(--dg-electric)]/30 bg-[color:var(--dg-electric)]/5",
};

const RULE_TYPES = ["block", "warn", "alert"];
const SEVERITIES = ["critical", "high", "medium", "low"];

export function PolicyCard({ policy, installationId }: { policy: any; installationId: string }) {
  const t = useT();
  const router = useRouter();
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [loading, setLoading] = useState<"toggle" | "save" | "delete" | null>(null);
  const [error, setError] = useState("");

  const [form, setForm] = useState({
    name: policy.name ?? "",
    rule_type: policy.rule_type ?? "block",
    severity: policy.severity ?? "high",
    description: policy.description ?? "",
    conditions: (policy.conditions ?? {}) as Record<string, string>,
  });
  const [condKey, setCondKey] = useState("");
  const [condVal, setCondVal] = useState("");

  async function patch(body: object) {
    const res = await fetch(`/api/policies/${policy.id}?installation_id=${encodeURIComponent(installationId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(10000),
    });
    if (!res.ok) {
      const d = await res.json().catch(() => ({}));
      throw new Error(d.detail || "Request failed");
    }
    return res.json();
  }

  async function toggleEnabled() {
    setLoading("toggle");
    setError("");
    try {
      await patch({ enabled: !policy.enabled });
      router.refresh();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(null);
    }
  }

  async function saveEdit() {
    setLoading("save");
    setError("");
    try {
      await patch({
        name: form.name,
        rule_type: form.rule_type,
        severity: form.severity,
        description: form.description || undefined,
        conditions: Object.keys(form.conditions).length > 0 ? form.conditions : undefined,
      });
      setEditing(false);
      router.refresh();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(null);
    }
  }

  async function deletePol() {
    setLoading("delete");
    setError("");
    try {
      const res = await fetch(`/api/policies/${policy.id}?installation_id=${encodeURIComponent(installationId)}`, { method: "DELETE", signal: AbortSignal.timeout(10000) });
      if (!res.ok && res.status !== 204) throw new Error("Delete failed");
      router.refresh();
    } catch (e: any) {
      setError(e.message);
      setLoading(null);
    }
  }

  function addCondition() {
    if (!condKey.trim()) return;
    setForm((f) => ({ ...f, conditions: { ...f.conditions, [condKey.trim()]: condVal.trim() } }));
    setCondKey(""); setCondVal("");
  }

  function removeCondition(k: string) {
    setForm((f) => { const c = { ...f.conditions }; delete c[k]; return { ...f, conditions: c }; });
  }

  if (editing) {
    return (
      <div className="px-4 py-4 bg-[color:var(--dg-surface-raised)]">
        <div className="flex items-center justify-between mb-4">
          <span className="font-sans font-medium text-[10px] uppercase tracking-widest text-[color:var(--dg-electric-bright)]">{t("policies.editTitle")}</span>
          <button onClick={() => setEditing(false)} className="font-mono text-[11px] text-[color:var(--dg-fg-subtle)] hover:text-[color:var(--dg-fg)] transition">{t("common.cancel")}</button>
        </div>
        <div className="space-y-3">
          <input
            value={form.name}
            onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
            placeholder={t("policies.namePlaceholder")}
            className="w-full rounded border border-[color:var(--dg-border)] bg-[color:var(--dg-canvas)] px-3 py-2 font-mono text-[12px] text-[color:var(--dg-fg)] focus:border-[color:var(--dg-electric)] focus:outline-none"
          />
          <div className="grid grid-cols-2 gap-3">
            <select
              value={form.rule_type}
              onChange={(e) => setForm((f) => ({ ...f, rule_type: e.target.value }))}
              className="w-full rounded border border-[color:var(--dg-border)] bg-[color:var(--dg-canvas)] px-3 py-2 font-mono text-[12px] text-[color:var(--dg-fg)] focus:border-[color:var(--dg-electric)] focus:outline-none"
            >
              {RULE_TYPES.map((r) => <option key={r} value={r}>{r}</option>)}
            </select>
            <select
              value={form.severity}
              onChange={(e) => setForm((f) => ({ ...f, severity: e.target.value }))}
              className="w-full rounded border border-[color:var(--dg-border)] bg-[color:var(--dg-canvas)] px-3 py-2 font-mono text-[12px] text-[color:var(--dg-fg)] focus:border-[color:var(--dg-electric)] focus:outline-none"
            >
              {SEVERITIES.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </div>
          <input
            value={form.description}
            onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))}
            placeholder={t("policies.descriptionPlaceholder")}
            className="w-full rounded border border-[color:var(--dg-border)] bg-[color:var(--dg-canvas)] px-3 py-2 font-mono text-[12px] text-[color:var(--dg-fg)] focus:border-[color:var(--dg-electric)] focus:outline-none"
          />
          {/* Conditions */}
          <div>
            <p className="font-sans font-medium text-[10px] uppercase tracking-widest text-[color:var(--dg-fg-subtle)] mb-1.5">{t("policies.conditions")}</p>
            {Object.entries(form.conditions).map(([k, v]) => (
              <div key={k} className="flex items-center gap-2 mb-1.5">
                <code className="flex-1 font-mono text-[11px] text-[color:var(--dg-electric-bright)] bg-[color:var(--dg-canvas)] border border-[color:var(--dg-border)] rounded px-2 py-1">
                  {k} = {v}
                </code>
                <button type="button" onClick={() => removeCondition(k)} aria-label={`Remove condition ${k}`} className="font-sans font-medium text-[12px] px-1 text-blocked">×</button>
              </div>
            ))}
            <div className="flex gap-2">
              <input value={condKey} onChange={(e) => setCondKey(e.target.value)} list="dg-policy-cond-keys" placeholder="event_type | resource_pattern | rule_id" aria-label="Condition key"
                className="flex-1 rounded border border-[color:var(--dg-border)] bg-[color:var(--dg-canvas)] px-2 py-1.5 font-mono text-[11px] text-[color:var(--dg-fg)] focus:border-[color:var(--dg-electric)] focus:outline-none" />
              <datalist id="dg-policy-cond-keys">
                <option value="event_type" />
                <option value="resource_pattern" />
                <option value="message_contains" />
                <option value="rule_id" />
                <option value="severity" />
              </datalist>
              <input value={condVal} onChange={(e) => setCondVal(e.target.value)} placeholder="aws_db_instance.*" aria-label="Condition value"
                className="flex-1 rounded border border-[color:var(--dg-border)] bg-[color:var(--dg-canvas)] px-2 py-1.5 font-mono text-[11px] text-[color:var(--dg-fg)] focus:border-[color:var(--dg-electric)] focus:outline-none" />
              <button type="button" onClick={addCondition} aria-label="Add condition"
                className="rounded border border-[color:var(--dg-border)] px-3 font-mono text-[11px] text-[color:var(--dg-fg-muted)] hover:text-[color:var(--dg-fg)] transition">+</button>
            </div>
          </div>
          {error && <p role="alert" className="font-mono text-[11px] text-blocked">✗ {error}</p>}
          <button
            onClick={saveEdit}
            disabled={loading === "save" || !form.name.trim()}
            className="w-full rounded bg-[color:var(--dg-electric)] py-2 font-sans font-semibold text-[11px] uppercase tracking-wide text-white hover:brightness-110 disabled:opacity-40 transition"
          >
            {loading === "save" ? t("policies.saving") : t("policies.saveChanges")}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex items-start gap-4 px-4 py-4 hover:bg-[color:var(--dg-surface-raised)] transition group">
      {/* Enabled dot */}
      <div className="mt-1 shrink-0">
        <span
          role="img"
          aria-label={policy.enabled ? (t("common.enabled") ?? "Enabled") : (t("common.disabled") ?? "Disabled")}
          className={`h-1.5 w-1.5 rounded-full inline-block ${policy.enabled ? "bg-allowed" : "bg-[color:var(--dg-fg-subtle)]"}`}
        />
      </div>

      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 flex-wrap mb-1">
          <span className={`rounded border px-1.5 py-0.5 font-sans font-medium text-[10px] uppercase tracking-widest ${TYPE_STYLE[policy.rule_type] ?? ""}`}>
            {policy.rule_type}
          </span>
          <span className="font-sans text-[13px] font-medium text-[color:var(--dg-fg)]">{policy.name}</span>
          {!policy.enabled && (
            <span className="font-sans font-medium text-[10px] text-[color:var(--dg-fg-subtle)]">{t("policies.disabled")}</span>
          )}
        </div>
        {policy.description && (
          <p className="text-[12px] text-[color:var(--dg-fg-muted)] mb-1.5">{policy.description}</p>
        )}
        <div className="flex items-center gap-4 flex-wrap font-sans font-medium text-[10px] text-[color:var(--dg-fg-subtle)]">
          {policy.conditions && (
            <span className="truncate max-w-xs">
              if {Object.entries(policy.conditions as Record<string, string>).map(([k, v]) => `${k}=${v}`).join(" · ")}
            </span>
          )}
          {policy.match_count > 0 && (
            <span className="text-warned shrink-0">↺ {t("policies.matches", { n: policy.match_count })}</span>
          )}
        </div>
        {error && <p role="alert" className="font-mono text-[11px] text-blocked mt-1">✗ {error}</p>}
      </div>

      {/* Actions — always keyboard & touch visible, full contrast on hover/focus */}
      <div className="shrink-0 flex items-center gap-1.5 opacity-85 group-hover:opacity-100 group-focus-within:opacity-100 transition">
        {/* Toggle enable/disable */}
        <button
          onClick={toggleEnabled}
          disabled={loading === "toggle"}
          title={policy.enabled ? t("policies.disable") : t("policies.enable")}
          className="rounded border border-[color:var(--dg-border)] px-2 py-1 font-sans font-medium text-[10px] uppercase tracking-widest text-[color:var(--dg-fg-muted)] hover:text-[color:var(--dg-fg)] hover:border-[color:var(--dg-electric)]/40 disabled:opacity-40 transition"
        >
          {loading === "toggle" ? "…" : policy.enabled ? t("policies.disable") : t("policies.enable")}
        </button>

        {/* Edit */}
        <button
          onClick={() => setEditing(true)}
          className="rounded border border-[color:var(--dg-border)] px-2 py-1 font-sans font-medium text-[10px] uppercase tracking-widest text-[color:var(--dg-fg-muted)] hover:text-[color:var(--dg-fg)] hover:border-[color:var(--dg-electric)]/40 transition"
        >
          {t("policies.edit")}
        </button>

        {/* Delete */}
        {confirmDelete ? (
          <div className="flex items-center gap-1">
            <button
              onClick={deletePol}
              disabled={loading === "delete"}
              className="rounded border border-blocked/30 bg-blocked/5 px-2 py-1 font-sans font-medium text-[10px] uppercase tracking-widest text-blocked hover:bg-blocked/10 disabled:opacity-40 transition"
            >
              {loading === "delete" ? "…" : t("policies.confirm")}
            </button>
            <button
              onClick={() => setConfirmDelete(false)}
              aria-label={t("common.cancel") ?? "Cancel delete"}
              className="px-1.5 py-1 font-sans font-medium text-[11px] text-[color:var(--dg-fg-subtle)] hover:text-[color:var(--dg-fg)] transition"
            >
              ✕
            </button>
          </div>
        ) : (
          <button
            onClick={() => setConfirmDelete(true)}
            className="rounded border border-[color:var(--dg-border)] px-2 py-1 font-sans font-medium text-[10px] uppercase tracking-widest text-[color:var(--dg-fg-muted)] hover:text-blocked hover:border-blocked/30 transition"
          >
            {t("common.delete")}
          </button>
        )}
      </div>
    </div>
  );
}

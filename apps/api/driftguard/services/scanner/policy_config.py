"""Policy-as-Code (.driftguard.yml / .driftguard.yaml) configuration & gate evaluation."""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .engine import ScanFinding, ScanResult

_SEV_ORDER = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
_VALID_SEVS = set(_SEV_ORDER.keys())


@dataclass
class PolicyConfig:
    ignore_paths: list[str] = field(default_factory=list)
    disable_rules: set[str] = field(default_factory=set)
    severity_overrides: dict[str, str] = field(default_factory=dict)
    fail_on: str | None = None
    compliance_frameworks: list[str] = field(default_factory=list)
    max_blast_radius: int | None = None
    max_monthly_cost_delta: float | None = None
    source_file: str | None = None

    @property
    def is_active(self) -> bool:
        return self.source_file is not None

    def should_ignore_path(self, rel_path: str) -> bool:
        norm = rel_path.replace("\\", "/").lstrip("./")
        for pat in self.ignore_paths:
            clean = pat.replace("\\", "/").lstrip("./")
            if not clean:
                continue
            if fnmatch.fnmatch(norm, clean) or norm.startswith(clean.rstrip("/") + "/") or norm == clean.rstrip("/"):
                return True
        return False


def load_policy_config(root: Path) -> PolicyConfig:
    """Load `.driftguard.yml` or `.driftguard.yaml` from `root` if present."""
    for name in (".driftguard.yml", ".driftguard.yaml"):
        cfg_path = root / name
        if cfg_path.is_file():
            return parse_policy_yaml(cfg_path.read_text(errors="replace"), source_file=name)
    return PolicyConfig()


def parse_policy_yaml(raw_yaml: str, *, source_file: str = ".driftguard.yml") -> PolicyConfig:
    import yaml

    data = yaml.safe_load(raw_yaml)
    if not isinstance(data, dict):
        return PolicyConfig(source_file=source_file)

    ignore_paths = [str(p) for p in (data.get("ignore_paths") or []) if p]
    disable_rules = {str(r).upper() for r in (data.get("disable_rules") or []) if r}

    overrides_raw = data.get("severity_overrides") or {}
    severity_overrides: dict[str, str] = {}
    if isinstance(overrides_raw, dict):
        for rule_id, sev in overrides_raw.items():
            s = str(sev).lower()
            if s in _VALID_SEVS:
                severity_overrides[str(rule_id).upper()] = s

    fail_on_raw = data.get("fail_on")
    fail_on = str(fail_on_raw).lower() if fail_on_raw and str(fail_on_raw).lower() in _VALID_SEVS else None

    frameworks = [str(f) for f in (data.get("compliance_frameworks") or []) if f]

    max_br = data.get("max_blast_radius")
    max_blast_radius = int(max_br) if isinstance(max_br, int | float) else None

    max_cost = data.get("max_monthly_cost_delta")
    max_monthly_cost_delta = float(max_cost) if isinstance(max_cost, int | float) else None

    return PolicyConfig(
        ignore_paths=ignore_paths,
        disable_rules=disable_rules,
        severity_overrides=severity_overrides,
        fail_on=fail_on,
        compliance_frameworks=frameworks,
        max_blast_radius=max_blast_radius,
        max_monthly_cost_delta=max_monthly_cost_delta,
        source_file=source_file,
    )


def apply_policy_to_findings(findings: list[ScanFinding], config: PolicyConfig) -> list[ScanFinding]:
    """Filter disabled rules/ignored paths and apply severity overrides."""
    from .engine import Severity

    filtered: list[ScanFinding] = []
    for f in findings:
        if config.should_ignore_path(f.file):
            continue
        rid = f.rule_id.upper()
        if rid in config.disable_rules:
            continue
        override = config.severity_overrides.get(rid)
        if override:
            f.severity = Severity(override)
        filtered.append(f)
    return filtered


def evaluate_policy_gate(
    result: ScanResult,
    config: PolicyConfig | None = None,
    *,
    monthly_cost_delta_usd: float = 0.0,
) -> dict[str, Any]:
    """Evaluate `.driftguard.yml` (or default high/critical) gate on a ScanResult."""
    cfg = config or PolicyConfig()
    threshold_name = cfg.fail_on or "high"
    threshold_val = _SEV_ORDER.get(threshold_name, 3)

    violations: list[str] = []
    blocking_findings = [f for f in result.findings if _SEV_ORDER.get(str(f.severity).lower(), 0) >= threshold_val]
    if blocking_findings:
        violations.append(
            f"{len(blocking_findings)} finding(s) meet or exceed fail_on='{threshold_name}' severity threshold"
        )

    if cfg.max_blast_radius is not None and result.blast_radius.blast_radius_score > cfg.max_blast_radius:
        br_score = result.blast_radius.blast_radius_score
        violations.append(f"Blast radius score {br_score} exceeds max_blast_radius={cfg.max_blast_radius}")

    if cfg.max_monthly_cost_delta is not None and monthly_cost_delta_usd > cfg.max_monthly_cost_delta:
        violations.append(
            f"Monthly cost delta ${monthly_cost_delta_usd:.2f} exceeds "
            f"max_monthly_cost_delta=${cfg.max_monthly_cost_delta:.2f}"
        )

    if violations:
        gate = "blocked"
    elif result.findings:
        gate = "warned"
    else:
        gate = "allowed"

    return {
        "passed": len(violations) == 0,
        "gate": gate,
        "fail_on": threshold_name,
        "violations": violations,
        "policy_file": cfg.source_file,
    }

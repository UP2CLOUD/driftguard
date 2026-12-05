"""Unified AST + Static IaC Scanner Engine (shared identically across API and CLI).

Scans:
  - Terraform & OpenTofu (`.tf`, `.tofu`) via `python-hcl2` AST + resilient fallback
  - Kubernetes manifests (`.yaml`, `.yml`)
  - GitHub Actions workflows (`.github/workflows/*.yml`, `*.yaml`)
  - Adversarial IaC prompt-injection payloads (`IAC-PI-001`)

Enriches findings with:
  - Regulatory compliance citations (DORA, NIS2, ISO 27001, GDPR, CIS)
  - Deterministic autofix patches & GitHub PR `suggestion` replacements
  - Cross-resource dependency & transitive blast-radius graph
  - Optional `.driftguard.yml` / `.driftguard.yaml` Policy-as-Code rules
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from .autofix import populate_autofixes
from .blast_radius import BlastRadiusSummary, compute_blast_radius_from_tf
from .compliance_catalog import compliance_refs_for_controls
from .policy_config import PolicyConfig, apply_policy_to_findings, load_policy_config

log = logging.getLogger(__name__)

_IGNORED_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    ".terraform",
    "build",
    "dist",
    "__pycache__",
    ".next",
    ".pnpm-store",
}


class Severity(StrEnum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Category(StrEnum):
    IAM = "iam"
    NETWORK = "network"
    ENCRYPTION = "encryption"
    STORAGE = "storage"
    COMPUTE = "compute"
    SECRETS = "secrets"
    KUBERNETES = "kubernetes"
    GITHUB_ACTIONS = "github_actions"
    BEST_PRACTICE = "best_practice"
    PROMPT_INJECTION = "prompt_injection"


@dataclass
class ScanFinding:
    rule_id: str
    severity: Severity
    category: Category
    title: str
    message: str
    file: str
    line: int | None
    resource: str | None = None
    suggestion: str | None = None
    docs_url: str | None = None
    controls: list[str] = field(default_factory=list)
    compliance: list[str] = field(default_factory=list)
    autofix_patch: str | None = None
    autofix_replacement: str | None = None
    autofix_end_line: int | None = None


@dataclass
class ScanResult:
    directory: str
    findings: list[ScanFinding] = field(default_factory=list)
    files_scanned: int = 0
    tf_files: int = 0
    k8s_files: int = 0
    gha_files: int = 0
    errors: list[str] = field(default_factory=list)
    blast_radius: BlastRadiusSummary = field(default_factory=BlastRadiusSummary)
    policy_config_applied: bool = False

    @property
    def critical(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.CRITICAL)

    @property
    def high(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.HIGH)

    @property
    def medium(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.MEDIUM)

    @property
    def low(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.LOW)

    @property
    def risk_score(self) -> int:
        weights = {Severity.CRITICAL: 40, Severity.HIGH: 20, Severity.MEDIUM: 8, Severity.LOW: 2}
        total = sum(weights.get(f.severity, 0) for f in self.findings)
        return min(100, total)


def _finalize_result(
    result: ScanResult,
    all_contents: dict[str, str],
    tf_contents: dict[str, str],
    policy_cfg: PolicyConfig | None = None,
) -> ScanResult:
    cfg = policy_cfg or PolicyConfig()
    if cfg.is_active:
        result.findings = apply_policy_to_findings(result.findings, cfg)
        result.policy_config_applied = True

    allowed_fw = cfg.compliance_frameworks if cfg.compliance_frameworks else None
    for f in result.findings:
        if not f.compliance and f.controls:
            f.compliance = compliance_refs_for_controls(f.controls, allowed_frameworks=allowed_fw)

    populate_autofixes(result.findings, all_contents)

    flagged_counts: dict[str, int] = {}
    for f in result.findings:
        if f.resource:
            flagged_counts[f.resource] = flagged_counts.get(f.resource, 0) + 1

    result.blast_radius = compute_blast_radius_from_tf(tf_contents, flagged_counts)
    return result


async def scan_directory(root: Path, *, policy_config: PolicyConfig | None = None) -> ScanResult:
    """Recursively scan `root` for Terraform/OpenTofu, K8s, GHA, and prompt-injection issues."""
    from .rules.github_actions import scan_gha_files
    from .rules.kubernetes import scan_k8s_files
    from .rules.prompt_injection import scan_prompt_injection_files
    from .rules.terraform import scan_tf_files

    result = ScanResult(directory=str(root))
    if not root.exists():
        result.errors.append(f"Directory not found: {root}")
        return result

    cfg = policy_config or load_policy_config(root)

    tf_files: list[Path] = []
    k8s_files: list[Path] = []

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _IGNORED_DIRS]
        dp = Path(dirpath)
        rel_parts = dp.relative_to(root).parts
        is_gha = rel_parts[:2] == (".github", "workflows")
        for fname in filenames:
            full = dp / fname
            rel_str = str(full.relative_to(root))
            if cfg.should_ignore_path(rel_str):
                continue
            if fname.endswith((".tf", ".tofu")):
                tf_files.append(full)
            elif (
                fname.endswith((".yaml", ".yml"))
                and not is_gha
                and ".github" not in rel_parts
                and fname not in (".driftguard.yml", ".driftguard.yaml")
            ):
                k8s_files.append(full)

    gha_dir = root / ".github" / "workflows"
    raw_gha = list(gha_dir.glob("*.yml")) + list(gha_dir.glob("*.yaml")) if gha_dir.exists() else []
    gha_files = [f for f in raw_gha if not cfg.should_ignore_path(str(f.relative_to(root)))]

    result.tf_files = len(tf_files)
    result.k8s_files = len(k8s_files)
    result.gha_files = len(gha_files)
    result.files_scanned = result.tf_files + result.k8s_files + result.gha_files

    all_iac_files = tf_files + k8s_files + gha_files

    tf_task = asyncio.to_thread(scan_tf_files, tf_files, root)
    k8s_task = asyncio.to_thread(scan_k8s_files, k8s_files, root)
    gha_task = asyncio.to_thread(scan_gha_files, gha_files, root)
    pi_task = asyncio.to_thread(scan_prompt_injection_files, all_iac_files, root)

    batches = await asyncio.gather(tf_task, k8s_task, gha_task, pi_task, return_exceptions=True)
    for b in batches:
        if isinstance(b, Exception):
            log.warning("scanner.error", extra={"error": str(b)})
            result.errors.append(str(b))
        elif isinstance(b, list):
            result.findings.extend(b)

    all_contents: dict[str, str] = {}
    tf_contents: dict[str, str] = {}
    for f in all_iac_files:
        try:
            rel = str(f.relative_to(root))
            txt = f.read_text(errors="replace")
            all_contents[rel] = txt
            if f.suffix in (".tf", ".tofu"):
                tf_contents[rel] = txt
        except Exception:  # noqa: S110
            pass

    _finalize_result(result, all_contents, tf_contents, cfg)

    log.info(
        "scanner.complete",
        extra={
            "directory": str(root),
            "files": result.files_scanned,
            "findings": len(result.findings),
            "critical": result.critical,
            "high": result.high,
        },
    )
    return result


def scan_snippets(
    files: dict[str, str],
    *,
    policy_config: PolicyConfig | None = None,
) -> ScanResult:
    """In-memory fast path (<5ms) for interactive web playground, MCP snippets, and unit tests."""
    from .rules.github_actions import _scan_single as scan_gha_single
    from .rules.kubernetes import _scan_single as scan_k8s_single
    from .rules.prompt_injection import scan_prompt_injection_text
    from .rules.terraform import _PAB_BUCKET_REF, _extract_resource_blocks
    from .rules.terraform import _scan_single as scan_tf_single

    result = ScanResult(directory="<memory>")
    tf_contents: dict[str, str] = {}
    all_contents: dict[str, str] = {}

    protected_s3: set[str] = set()
    has_any_pab = False
    has_req_providers = False

    for rel, content in files.items():
        if rel in (".driftguard.yml", ".driftguard.yaml"):
            continue
        all_contents[rel] = content
        if rel.endswith((".tf", ".tofu")):
            tf_contents[rel] = content
            if "required_providers" in content:
                has_req_providers = True
            for rtype, _rn, body, _ln in _extract_resource_blocks(content):
                if rtype == "aws_s3_bucket_public_access_block":
                    has_any_pab = True
                    for ref in _PAB_BUCKET_REF.finditer(body):
                        protected_s3.add(ref.group(1))

    for rel, content in all_contents.items():
        if rel.endswith((".tf", ".tofu")):
            result.tf_files += 1
            result.findings.extend(
                scan_tf_single(
                    content,
                    rel,
                    protected_s3_buckets=protected_s3,
                    repo_has_any_pab=has_any_pab,
                    repo_has_required_providers=has_req_providers,
                )
            )
        elif ".github/workflows/" in rel.replace("\\", "/") or (
            rel.endswith((".yml", ".yaml")) and ("on:" in content and "jobs:" in content)
        ):
            result.gha_files += 1
            result.findings.extend(scan_gha_single(content, rel))
        elif rel.endswith((".yml", ".yaml")):
            result.k8s_files += 1
            result.findings.extend(scan_k8s_single(content, rel))

        result.findings.extend(scan_prompt_injection_text(content, rel))

    result.files_scanned = result.tf_files + result.k8s_files + result.gha_files
    return _finalize_result(result, all_contents, tf_contents, policy_config)


def scan_directory_sync(root: Path, *, policy_config: PolicyConfig | None = None) -> ScanResult:
    """Synchronous wrapper for Celery workers and CLI invocation."""
    return asyncio.run(scan_directory(root, policy_config=policy_config))

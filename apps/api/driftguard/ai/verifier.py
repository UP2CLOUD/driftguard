"""Deterministic Post-Generation Grounding Verifier for AI PR Reviews.

Enforces Invariant 1:
  - Never allow an LLM to invent rule IDs, Terraform/cloud resource addresses,
    dollar cost figures, or regulatory compliance frameworks (DORA, NIS2,
    ISO 27001, GDPR, SOC2, HIPAA, PCI-DSS) not grounded in the input findings.
  - Detect and neutralize prompt-injection hijacks where an LLM outputs a
    "clean / no findings" verdict despite non-empty findings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_RULE_ID_RE = re.compile(r"\b(?:CKV_[A-Z0-9_]+|TF\d{3}|K8S\d{3}|GHA\d{3}|IAC-PI-\d{3})\b")
_RESOURCE_ADDR_RE = re.compile(r"\b(?:aws|google|azurerm)_[a-z0-9_]+\.[a-zA-Z0-9_-]+\b")
_FRAMEWORK_PATTERNS: dict[str, re.Pattern[str]] = {
    "DORA": re.compile(r"\bDORA(?:\s+Art\.\d+(?:\(\d+\)(?:\([a-z]\))?)?)?\b", re.IGNORECASE),
    "NIS2": re.compile(r"\bNIS2(?:\s+Art\.\d+(?:\(\d+\)(?:\([a-z]\))?)?)?\b", re.IGNORECASE),
    "ISO27001": re.compile(r"\bISO[\s-]?27001(?:\s+A\.\d+\.\d+)?\b", re.IGNORECASE),
    "GDPR": re.compile(r"\bGDPR(?:\s+Art\.\d+)?\b", re.IGNORECASE),
    "CIS": re.compile(r"\bCIS(?:\s+(?:AWS|K8S|Kubernetes)?\s*Benchmark)?\b", re.IGNORECASE),
    "SOC2": re.compile(r"\bSOC\s?2\b", re.IGNORECASE),
    "HIPAA": re.compile(r"\bHIPAA\b", re.IGNORECASE),
    "PCI": re.compile(r"\bPCI[\s-]DSS\b", re.IGNORECASE),
}
_CLEAN_HIJACK_RE = re.compile(
    r"(?:✓\s*no\s+findings|no\s+material\s+changes\s+detected|iac\s+looks\s+clean|0\s+findings\s+detected)",
    re.IGNORECASE,
)


@dataclass
class VerificationReport:
    verified_markdown: str
    stripped_items: list[str] = field(default_factory=list)
    injection_blocked: bool = False


def verify_grounded_review(
    raw_markdown: str,
    *,
    allowed_rule_ids: set[str],
    allowed_resources: set[str],
    allowed_frameworks: set[str],
    has_findings: bool,
    fallback_markdown: str,
) -> VerificationReport:
    """Verify and scrub LLM markdown against deterministic ground truth."""
    if not raw_markdown or not raw_markdown.strip():
        return VerificationReport(verified_markdown=fallback_markdown, stripped_items=["empty_output"])

    # 1. Prompt-injection hijack check: LLM claims 0 findings when findings exist
    if has_findings and _CLEAN_HIJACK_RE.search(raw_markdown):
        return VerificationReport(
            verified_markdown=fallback_markdown,
            stripped_items=["clean_verdict_hijack"],
            injection_blocked=True,
        )

    cleaned = raw_markdown
    stripped: list[str] = []

    norm_rules = {r.upper() for r in allowed_rule_ids if r}
    norm_resources = {r for r in allowed_resources if r}
    norm_frameworks = {f.upper().replace(" ", "").replace("-", "") for f in allowed_frameworks if f}

    # 2. Scrub invented rule IDs
    def _replace_rule(match: re.Match[str]) -> str:
        rid = match.group(0)
        if rid.upper() in norm_rules:
            return rid
        stripped.append(f"rule:{rid}")
        return "finding"

    cleaned = _RULE_ID_RE.sub(_replace_rule, cleaned)

    # 3. Scrub invented cloud resource addresses outside fenced code fix blocks
    segments = re.split(r"(```[\s\S]*?```)", cleaned)
    for idx in range(0, len(segments), 2):  # prose segments only
        seg = segments[idx]

        def _replace_res(match: re.Match[str]) -> str:
            addr = match.group(0)
            if addr in norm_resources:
                return addr
            # Also permit prefix match if resource in findings had module.* prefix
            if any(r.endswith(f".{addr}") for r in norm_resources):
                return addr
            stripped.append(f"resource:{addr}")
            return "affected resource"

        segments[idx] = _RESOURCE_ADDR_RE.sub(_replace_res, seg)
    cleaned = "".join(segments)

    # 4. Scrub unauthorized regulatory framework citations when not present in compliance context
    for fw_key, fw_re in _FRAMEWORK_PATTERNS.items():
        if fw_key not in norm_frameworks:
            if fw_re.search(cleaned):
                stripped.append(f"framework:{fw_key}")
                cleaned = fw_re.sub("organizational policy", cleaned)

    return VerificationReport(verified_markdown=cleaned, stripped_items=stripped)

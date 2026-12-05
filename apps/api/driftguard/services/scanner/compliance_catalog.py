"""Canonical compliance control -> regulatory framework mapping for static & AST findings."""

from __future__ import annotations

CONTROL_ALIASES: dict[str, str] = {
    "least_privilege": "access_control",
    "secrets_management": "access_control",
    "network_exposure": "public_exposure",
    "data_protection": "encryption_at_rest",
    "container_isolation": "container_security",
    "supply_chain": "change_management",
    "resource_management": "change_management",
    "ai_safety": "change_management",
    "injection_prevention": "vulnerability_management",
}

CONTROL_FRAMEWORKS: dict[str, tuple[str, ...]] = {
    "encryption_at_rest": (
        "DORA Art.9",
        "NIS2 Art.21(2)(h)",
        "ISO 27001 A.8.24",
        "GDPR Art.32",
    ),
    "encryption_in_transit": (
        "DORA Art.9",
        "NIS2 Art.21(2)(h)",
        "ISO 27001 A.8.20",
        "ISO 27001 A.8.24",
    ),
    "public_exposure": (
        "DORA Art.9",
        "NIS2 Art.21(2)(e)",
        "ISO 27001 A.8.22",
        "CIS Benchmark",
    ),
    "logging_audit": (
        "DORA Art.10",
        "NIS2 Art.21(2)(b)",
        "ISO 27001 A.8.15",
    ),
    "access_control": (
        "DORA Art.9",
        "NIS2 Art.21(2)(i)",
        "ISO 27001 A.5.15",
        "ISO 27001 A.8.2",
    ),
    "backup_retention": (
        "DORA Art.11",
        "DORA Art.12",
        "NIS2 Art.21(2)(c)",
        "ISO 27001 A.8.13",
    ),
    "vulnerability_management": (
        "DORA Art.11",
        "NIS2 Art.21(2)(c)",
        "ISO 27001 A.8.8",
    ),
    "change_management": (
        "DORA Art.16",
        "NIS2 Art.21(2)(e)",
        "ISO 27001 A.8.32",
    ),
    "container_security": (
        "NIS2 Art.21(2)(e)",
        "ISO 27001 A.8.9",
        "CIS K8S Benchmark",
    ),
}


def canonical_controls(raw_controls: list[str] | tuple[str, ...]) -> list[str]:
    """Normalize control aliases to canonical control IDs while preserving order."""
    seen: set[str] = set()
    out: list[str] = []
    for c in raw_controls:
        canon = CONTROL_ALIASES.get(c, c)
        if canon in CONTROL_FRAMEWORKS and canon not in seen:
            seen.add(canon)
            out.append(canon)
    return out


def compliance_refs_for_controls(
    raw_controls: list[str] | tuple[str, ...],
    allowed_frameworks: list[str] | None = None,
) -> list[str]:
    """Return deduplicated regulatory citations (e.g. 'DORA Art.9') for control tags."""
    allowed_norm: set[str] | None = None
    if allowed_frameworks:
        allowed_norm = {f.upper().replace(" ", "").replace("-", "") for f in allowed_frameworks}

    refs: list[str] = []
    seen: set[str] = set()
    for cid in canonical_controls(raw_controls):
        for ref in CONTROL_FRAMEWORKS.get(cid, ()):
            if allowed_norm is not None:
                prefix = ref.split()[0].upper().replace(" ", "")
                # Handle "ISO 27001 ..." -> "ISO27001"
                if ref.upper().startswith("ISO 27001"):
                    prefix = "ISO27001"
                if prefix not in allowed_norm:
                    continue
            if ref not in seen:
                seen.add(ref)
                refs.append(ref)
    return refs

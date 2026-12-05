"""Deterministic Cross-Resource Dependency & Blast-Radius Graph for Terraform / OpenTofu."""

from __future__ import annotations

import re
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

CRITICAL_STATEFUL_TYPES = frozenset(
    {
        "aws_db_instance",
        "aws_rds_cluster",
        "aws_rds_cluster_instance",
        "aws_dynamodb_table",
        "aws_s3_bucket",
        "aws_kms_key",
        "aws_iam_role",
        "aws_iam_policy",
        "aws_vpc",
        "aws_subnet",
        "aws_eks_cluster",
        "aws_secretsmanager_secret",
        "google_sql_database_instance",
        "google_storage_bucket",
        "google_kms_crypto_key",
        "google_container_cluster",
        "google_service_account",
        "azurerm_mssql_server",
        "azurerm_postgresql_flexible_server",
        "azurerm_storage_account",
        "azurerm_key_vault",
        "azurerm_kubernetes_cluster",
    }
)

_RESOURCE_HEADER_RE = re.compile(r'resource\s+"([^"]+)"\s+"([^"]+)"\s*\{', re.MULTILINE)
_RESOURCE_REF_RE = re.compile(r"\b((?:aws|google|azurerm|kubernetes|helm)_[a-z0-9_]+)\.([a-zA-Z0-9_-]+)\b")


@dataclass
class BlastRadiusSummary:
    nodes: list[dict[str, Any]] = field(default_factory=list)
    edges: list[dict[str, str]] = field(default_factory=list)
    high_impact_roots: list[str] = field(default_factory=list)
    affected_dependents: int = 0
    blast_radius_score: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "nodes": self.nodes,
            "edges": self.edges,
            "high_impact_roots": self.high_impact_roots,
            "affected_dependents": self.affected_dependents,
            "blast_radius_score": self.blast_radius_score,
        }


def _extract_blocks(content: str) -> list[tuple[str, str, str]]:
    blocks: list[tuple[str, str, str]] = []
    for match in _RESOURCE_HEADER_RE.finditer(content):
        rtype, rname = match.group(1), match.group(2)
        depth = 1
        i = match.end()
        in_quote = False
        while i < len(content) and depth > 0:
            ch = content[i]
            if ch == '"' and (i == 0 or content[i - 1] != "\\"):
                in_quote = not in_quote
            elif not in_quote:
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
            i += 1
        blocks.append((rtype, rname, content[match.end() : max(match.end(), i - 1)]))
    return blocks


def compute_blast_radius_from_tf(
    tf_contents: dict[str, str],
    flagged_resources: dict[str, int] | None = None,
) -> BlastRadiusSummary:
    """Build cross-resource reference graph across `.tf`/`.tofu` contents.

    Edge semantics: `source` (dependent) -> `target` (dependency it references).
    If `target` is modified, misconfigured, or deleted, `source` is in its blast radius.
    """
    flagged = flagged_resources or {}
    declared: dict[str, tuple[str, str]] = {}  # addr -> (rtype, file)
    bodies: dict[str, str] = {}

    for rel_path, content in tf_contents.items():
        for rtype, rname, body in _extract_blocks(content):
            addr = f"{rtype}.{rname}"
            declared[addr] = (rtype, rel_path)
            bodies[addr] = body

    if not declared:
        return BlastRadiusSummary()

    # rev_adj[target] = set of dependents that reference target
    rev_adj: dict[str, set[str]] = defaultdict(set)
    edges: list[dict[str, str]] = []
    seen_edges: set[tuple[str, str]] = set()

    for addr, body in bodies.items():
        for ref_match in _RESOURCE_REF_RE.finditer(body):
            ref_addr = f"{ref_match.group(1)}.{ref_match.group(2)}"
            if ref_addr != addr and ref_addr in declared:
                if (addr, ref_addr) not in seen_edges:
                    seen_edges.add((addr, ref_addr))
                    rev_adj[ref_addr].add(addr)
                    edges.append({"source": addr, "target": ref_addr})

    return _summarize_graph(declared, rev_adj, edges, flagged)


def compute_blast_radius_from_plan(plan_json: dict[str, Any]) -> BlastRadiusSummary:
    """Compute blast radius from a Terraform `show -json` plan payload."""
    declared: dict[str, tuple[str, str]] = {}
    flagged: dict[str, int] = {}

    for rc in plan_json.get("resource_changes", []):
        addr = rc.get("address", "")
        rtype = rc.get("type", "")
        actions = rc.get("change", {}).get("actions", ["no-op"])
        if not addr or not rtype:
            continue
        declared[addr] = (rtype, rc.get("module_address") or "root")
        if actions not in (["no-op"], ["read"]):
            flagged[addr] = 2 if ("delete" in actions or set(actions) == {"delete", "create"}) else 1

    rev_adj: dict[str, set[str]] = defaultdict(set)
    edges: list[dict[str, str]] = []
    seen_edges: set[tuple[str, str]] = set()

    config_resources = plan_json.get("configuration", {}).get("root_module", {}).get("resources", [])
    for res in config_resources:
        addr = res.get("address", "")
        if not addr:
            continue
        rtype = res.get("type", "")
        if addr not in declared and rtype:
            declared[addr] = (rtype, "root")

        refs: set[str] = set(res.get("depends_on") or [])
        exprs = res.get("expressions") or {}
        _collect_plan_references(exprs, refs)
        for ref in refs:
            # Normalize attribute suffix e.g. aws_vpc.main.id -> aws_vpc.main
            parts = ref.split(".")
            cand = ".".join(parts[:2]) if len(parts) >= 2 and not parts[0].startswith("module") else ref
            if cand != addr and cand in declared and (addr, cand) not in seen_edges:
                seen_edges.add((addr, cand))
                rev_adj[cand].add(addr)
                edges.append({"source": addr, "target": cand})

    return _summarize_graph(declared, rev_adj, edges, flagged)


def _collect_plan_references(obj: Any, out: set[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "references" and isinstance(v, list):
                for item in v:
                    if isinstance(item, str):
                        out.add(item)
            else:
                _collect_plan_references(v, out)
    elif isinstance(obj, list):
        for item in obj:
            _collect_plan_references(item, out)


def _transitive_dependents(start: str, rev_adj: dict[str, set[str]]) -> set[str]:
    visited: set[str] = set()
    queue: deque[str] = deque(rev_adj.get(start, ()))
    while queue:
        curr = queue.popleft()
        if curr in visited or curr == start:
            continue
        visited.add(curr)
        for nxt in rev_adj.get(curr, ()):
            if nxt not in visited:
                queue.append(nxt)
    return visited


def _summarize_graph(
    declared: dict[str, tuple[str, str]],
    rev_adj: dict[str, set[str]],
    edges: list[dict[str, str]],
    flagged: dict[str, int],
) -> BlastRadiusSummary:
    nodes: list[dict[str, Any]] = []
    high_impact_roots: list[str] = []
    impacted_union: set[str] = set()
    raw_score = 0

    for addr in sorted(declared):
        rtype, file_or_mod = declared[addr]
        is_stateful = rtype in CRITICAL_STATEFUL_TYPES or "state" in addr.lower()
        trans = _transitive_dependents(addr, rev_adj)
        direct = len(rev_adj.get(addr, ()))
        f_count = flagged.get(addr, 0)

        nodes.append(
            {
                "id": addr,
                "type": rtype,
                "file": file_or_mod,
                "is_critical_stateful": is_stateful,
                "direct_dependents": direct,
                "transitive_dependents": len(trans),
                "finding_count": f_count,
            }
        )

        if f_count > 0:
            impacted_union.update(trans)
            weight = (25 if is_stateful else 10) + len(trans) * 12
            raw_score += weight
            if is_stateful or len(trans) >= 1:
                high_impact_roots.append(addr)
        elif is_stateful and len(trans) >= 2:
            high_impact_roots.append(addr)

    score = min(100, raw_score)
    return BlastRadiusSummary(
        nodes=nodes,
        edges=edges,
        high_impact_roots=high_impact_roots,
        affected_dependents=len(impacted_union),
        blast_radius_score=score,
    )

"""DriftGuard Model Context Protocol (MCP) Server over stdio (`dg mcp`).

Enables AI coding agents (Cursor, Claude Code, Antigravity, Windsurf, Codex)
to run deterministic AST security scans, Terraform plan blast-radius checks,
rule lookups, and `.driftguard.yml` policy gates *before* committing or opening PRs.

Supports both newline-delimited JSON-RPC 2.0 (MCP standard stdio) and
`Content-Length:` framed JSON-RPC messages with zero external dependencies.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, BinaryIO, TextIO

from driftguard_cli import __version__
from driftguard_cli.plan import parse_plan, parse_plan_dict
from driftguard_cli.scanner.engine import scan_directory, scan_snippets
from driftguard_cli.scanner.policy_config import (
    evaluate_policy_gate,
    load_policy_config,
    parse_policy_yaml,
)
from driftguard_cli.scanner.rules.registry import get_all_rules, get_rule_by_id

PROTOCOL_VERSION = "2024-11-05"

TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "driftguard_scan_path",
        "description": (
            "Scan a directory or inline IaC files (.tf, .tofu, K8s YAML, GitHub Actions) "
            "using DriftGuard's deterministic HCL2 AST scanner, returning risk score, "
            "policy gate, blast-radius graph, DORA/NIS2/ISO 27001 citations, and autofix patches."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Directory path to scan (optional when `files` map is provided).",
                },
                "files": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "Optional inline map of {relative_filename: file_contents} for unsaved code.",
                },
                "include_autofix": {
                    "type": "boolean",
                    "default": True,
                    "description": "Include unified diff autofix_patch on supported findings.",
                },
            },
        },
    },
    {
        "name": "driftguard_analyze_plan",
        "description": (
            "Analyze a Terraform or OpenTofu `terraform show -json` plan file or JSON object "
            "for deterministic 0-100 risk score, destructive actions, and blast-radius graph."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "plan_path": {
                    "type": "string",
                    "description": "Path to a plan.json file.",
                },
                "plan_json": {
                    "type": "object",
                    "description": "Inline parsed Terraform plan JSON object.",
                },
            },
        },
    },
    {
        "name": "driftguard_explain_rule",
        "description": (
            "Retrieve detailed remediation guidance, DORA/NIS2/ISO 27001 regulatory controls, "
            "and a secure HCL/YAML example for a DriftGuard rule ID (e.g. TF014, K8S001, GHA005, IAC-PI-001)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "rule_id": {
                    "type": "string",
                    "description": "Rule ID to explain, or 'ALL' to list all 40 rules.",
                }
            },
            "required": ["rule_id"],
        },
    },
    {
        "name": "driftguard_check_policy",
        "description": (
            "Evaluate `.driftguard.yml` Policy-as-Code gates (severity threshold, max_blast_radius, "
            "max_monthly_cost_delta) against a directory before opening a pull request."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Directory path to evaluate.",
                },
                "policy_yaml": {
                    "type": "string",
                    "description": "Optional inline .driftguard.yml override.",
                },
                "monthly_cost_delta_usd": {
                    "type": "number",
                    "default": 0.0,
                    "description": "Estimated monthly cost delta in USD (if known).",
                },
            },
            "required": ["path"],
        },
    },
]


def execute_tool(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute one MCP tool synchronously and return structured JSON payload."""
    args = arguments or {}

    if name == "driftguard_scan_path":
        include_autofix = bool(args.get("include_autofix", True))
        inline_files = args.get("files")
        policy_cfg = None
        if isinstance(inline_files, dict) and inline_files:
            result = scan_snippets({str(k): str(v) for k, v in inline_files.items()})
        else:
            target = Path(str(args.get("path", ".")))
            if not target.exists() or not target.is_dir():
                raise ValueError(f"Directory not found: {target}")
            policy_cfg = load_policy_config(target)
            result = asyncio.run(scan_directory(target, policy_config=policy_cfg))

        gate_info = evaluate_policy_gate(result, policy_cfg)
        br = result.blast_radius
        return {
            "risk_score": result.risk_score,
            "gate": gate_info["gate"],
            "summary": {
                "critical": result.critical,
                "high": result.high,
                "medium": result.medium,
                "low": result.low,
                "files_scanned": result.files_scanned,
            },
            "blast_radius": {
                "high_impact_roots": br.high_impact_roots,
                "affected_dependents": br.affected_dependents,
                "blast_radius_score": br.blast_radius_score,
                "nodes": br.nodes,
                "edges": br.edges,
            },
            "findings": [
                {
                    "rule_id": f.rule_id,
                    "severity": str(f.severity),
                    "file": f.file,
                    "line": f.line,
                    "resource": f.resource,
                    "title": f.title,
                    "message": f.message,
                    "suggestion": f.suggestion,
                    "compliance": f.compliance,
                    "autofix_patch": f.autofix_patch if include_autofix else None,
                }
                for f in result.findings
            ],
        }

    if name == "driftguard_analyze_plan":
        inline_plan = args.get("plan_json")
        if isinstance(inline_plan, dict):
            summary = parse_plan_dict(inline_plan)
        else:
            p_str = args.get("plan_path")
            if not p_str:
                raise ValueError("Provide either `plan_path` or `plan_json`.")
            p_path = Path(str(p_str))
            if not p_path.is_file():
                raise ValueError(f"Plan file not found: {p_path}")
            summary = parse_plan(p_path)

        return {
            "tf_version": summary.tf_version,
            "risk_score": summary.risk_score,
            "risk_level": summary.risk_level,
            "risk_factors": summary.risk_factors,
            "blast_radius": summary.blast_radius,
            "summary": {
                "creates": summary.creates,
                "updates": summary.updates,
                "deletes": summary.deletes,
                "replaces": summary.replaces,
                "total": len(summary.changes),
            },
        }

    if name == "driftguard_explain_rule":
        rid = str(args.get("rule_id", "")).strip()
        if rid.upper() == "ALL":
            return {"count": 40, "rules": get_all_rules()}
        rule = get_rule_by_id(rid)
        if rule is None:
            raise ValueError(f"Unknown rule_id '{rid}'. Pass 'ALL' to list all rules.")
        return rule

    if name == "driftguard_check_policy":
        target = Path(str(args.get("path", ".")))
        if not target.exists() or not target.is_dir():
            raise ValueError(f"Directory not found: {target}")
        raw_yaml = args.get("policy_yaml")
        cfg = parse_policy_yaml(str(raw_yaml)) if raw_yaml else load_policy_config(target)
        result = asyncio.run(scan_directory(target, policy_config=cfg))
        cost_delta = float(args.get("monthly_cost_delta_usd", 0.0) or 0.0)
        verdict = evaluate_policy_gate(result, cfg, monthly_cost_delta_usd=cost_delta)
        return {
            **verdict,
            "risk_score": result.risk_score,
            "blast_radius_score": result.blast_radius.blast_radius_score,
            "findings_count": len(result.findings),
        }

    raise KeyError(f"Unknown MCP tool: {name}")


def handle_rpc_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 request/notification and return a response dict (or None)."""
    method = msg.get("method", "")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    # Notifications carry no `id`
    if msg_id is None:
        return None

    if method == "initialize":
        client_ver = params.get("protocolVersion") if isinstance(params, dict) else None
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": client_ver or PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "driftguard-mcp", "version": __version__},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS_SPEC}}

    if method == "tools/call":
        t_name = str(params.get("name", ""))
        t_args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        try:
            payload = execute_tool(t_name, t_args)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                    "structuredContent": payload,
                    "isError": False,
                },
            }
        except KeyError as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32601, "message": str(exc)},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def _read_next_message(stream: BinaryIO) -> tuple[dict[str, Any] | None, bool]:
    """Read next JSON-RPC message supporting both Content-Length framing and newline JSON."""
    while True:
        first = stream.readline()
        if not first:
            return None, False
        stripped = first.strip()
        if not stripped:
            continue

        if stripped.lower().startswith(b"content-length:"):
            length = int(stripped.split(b":", 1)[1].strip())
            # Consume remaining headers up to blank line
            while True:
                hdr = stream.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stream.read(length)
            return json.loads(body.decode("utf-8")), True

        return json.loads(stripped.decode("utf-8")), False


def serve_stdio(
    stdin: BinaryIO | None = None,
    stdout_text: TextIO | None = None,
) -> None:
    """Run the MCP JSON-RPC loop over stdio until EOF."""
    in_stream = stdin or sys.stdin.buffer
    out_stream = stdout_text or sys.stdout

    while True:
        try:
            msg, framed = _read_next_message(in_stream)
        except json.JSONDecodeError as exc:
            err = json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}})
            out_stream.write(err + "\n")
            out_stream.flush()
            continue

        if msg is None:
            break

        resp = handle_rpc_message(msg)
        if resp is None:
            continue

        encoded = json.dumps(resp)
        if framed:
            raw_bytes = encoded.encode("utf-8")
            out_stream.write(f"Content-Length: {len(raw_bytes)}\r\n\r\n{encoded}")
        else:
            out_stream.write(encoded + "\n")
        out_stream.flush()

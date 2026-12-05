"""Tests for Workstream 3: `dg mcp` stdio JSON-RPC server and root `action.yml` schema."""

from __future__ import annotations

import io
import json
from pathlib import Path

import yaml

from driftguard_cli.mcp_server import handle_rpc_message, serve_stdio


def test_mcp_initialize_and_tools_list():
    init_resp = handle_rpc_message(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}
    )
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "driftguard-mcp"
    assert "tools" in init_resp["result"]["capabilities"]

    list_resp = handle_rpc_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert list_resp is not None
    tool_names = {t["name"] for t in list_resp["result"]["tools"]}
    assert tool_names == {
        "driftguard_scan_path",
        "driftguard_analyze_plan",
        "driftguard_explain_rule",
        "driftguard_check_policy",
    }


def test_mcp_scan_path_matches_agent_contract(tmp_path: Path):
    (tmp_path / "db.tf").write_text(
        'resource "aws_db_instance" "prod" {\n'
        "  publicly_accessible = true\n"
        "  skip_final_snapshot = true\n"
        "}\n"
        'resource "aws_ecs_service" "api" {\n'
        "  name = aws_db_instance.prod.address\n"
        "}\n"
    )
    resp = handle_rpc_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "driftguard_scan_path", "arguments": {"path": str(tmp_path), "include_autofix": True}},
        }
    )
    assert resp is not None
    assert resp["result"]["isError"] is False
    data = resp["result"]["structuredContent"]
    assert data["gate"] == "blocked"
    assert data["risk_score"] >= 60
    assert data["blast_radius"]["affected_dependents"] == 1
    tf014 = next(f for f in data["findings"] if f["rule_id"] == "TF014")
    assert "DORA Art.9" in tf014["compliance"]
    assert "publicly_accessible = false" in tf014["autofix_patch"]


def test_mcp_explain_rule_analyze_plan_and_check_policy(tmp_path: Path):
    explain = handle_rpc_message(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "driftguard_explain_rule", "arguments": {"rule_id": "IAC-PI-001"}},
        }
    )
    assert explain is not None
    assert explain["result"]["structuredContent"]["severity"] == "critical"

    plan_resp = handle_rpc_message(
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "driftguard_analyze_plan",
                "arguments": {
                    "plan_json": {
                        "terraform_version": "1.9.8",
                        "resource_changes": [
                            {
                                "address": "aws_rds_cluster.prod",
                                "type": "aws_rds_cluster",
                                "change": {"actions": ["delete"]},
                            }
                        ],
                    }
                },
            },
        }
    )
    assert plan_resp is not None
    assert plan_resp["result"]["structuredContent"]["risk_score"] >= 80

    (tmp_path / ".driftguard.yml").write_text("fail_on: critical\nmax_monthly_cost_delta: 100\n")
    (tmp_path / "main.tf").write_text('resource "aws_s3_bucket" "b" {\n  force_destroy = true\n}\n')
    pol_resp = handle_rpc_message(
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {
                "name": "driftguard_check_policy",
                "arguments": {"path": str(tmp_path), "monthly_cost_delta_usd": 250.0},
            },
        }
    )
    assert pol_resp is not None
    pol_data = pol_resp["result"]["structuredContent"]
    assert pol_data["passed"] is False
    assert pol_data["gate"] == "blocked"
    assert any("max_monthly_cost_delta" in v for v in pol_data["violations"])


def test_mcp_stdio_supports_both_newline_and_content_length_framing():
    req1 = json.dumps({"jsonrpc": "2.0", "id": 10, "method": "ping"}).encode("utf-8") + b"\n"
    notif = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode("utf-8") + b"\n"
    body2 = json.dumps({"jsonrpc": "2.0", "id": 11, "method": "ping"}).encode("utf-8")
    req2 = f"Content-Length: {len(body2)}\r\n\r\n".encode("ascii") + body2

    stdin = io.BytesIO(req1 + notif + req2)
    stdout = io.StringIO()
    serve_stdio(stdin=stdin, stdout_text=stdout)
    output = stdout.getvalue()
    assert '"id": 10' in output
    assert "Content-Length:" in output
    assert '"id": 11' in output


def test_root_github_action_yml_is_valid_composite_action():
    repo_root = Path(__file__).resolve().parents[3]
    action_path = repo_root / "action.yml"
    assert action_path.is_file()
    doc = yaml.safe_load(action_path.read_text())
    assert doc["runs"]["using"] == "composite"
    assert {"path", "plan-file", "fail-on", "sarif-upload", "post-pr-summary"}.issubset(doc["inputs"].keys())
    assert {"risk-score", "gate", "findings-count", "sarif-file"}.issubset(doc["outputs"].keys())

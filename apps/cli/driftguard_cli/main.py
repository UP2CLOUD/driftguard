"""DriftGuard CLI entry point (`dg` / `driftguard`)."""

from __future__ import annotations

import asyncio
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from driftguard_cli import __version__

app = typer.Typer(
    name="dg",
    help=(
        "DriftGuard — AST & static IaC security scanner and MCP runtime guardrail "
        "for Terraform, OpenTofu, Kubernetes, and GitHub Actions."
    ),
    no_args_is_help=True,
    rich_markup_mode="rich",
)

console = Console()
err_console = Console(stderr=True)


class OutputFormat(StrEnum):
    TABLE = "table"
    JSON = "json"
    SARIF = "sarif"


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"driftguard-cli [bold cyan]{__version__}[/bold cyan]")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool | None,
        typer.Option("--version", "-V", callback=_version_callback, is_eager=True, help="Show version and exit."),
    ] = None,
) -> None:
    pass


@app.command()
def scan(
    paths: Annotated[
        list[Path] | None,
        typer.Argument(help="Directory path(s) to scan. Defaults to current directory.", show_default=False),
    ] = None,
    output: Annotated[OutputFormat, typer.Option("-o", "--output", help="Output format.")] = OutputFormat.TABLE,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Show fix suggestions and file locations.")] = False,
    min_severity: Annotated[
        str,
        typer.Option("--min-severity", "-s", help="Minimum severity to report (info/low/medium/high/critical)."),
    ] = "info",
    fail_on: Annotated[
        str | None,
        typer.Option("--fail-on", help="Exit code 1 if findings at or above this severity exist. E.g. --fail-on high"),
    ] = None,
    fix: Annotated[
        bool,
        typer.Option("--fix", help="Apply deterministic autofixes to safe rules (or preview with --dry-run)."),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run", help="When combined with --fix, preview unified diff patches without modifying files."
        ),
    ] = False,
) -> None:
    """Scan one or more directories for Terraform/OpenTofu, Kubernetes, GitHub Actions, and prompt-injection issues."""
    from driftguard_cli.output import console as out_console
    from driftguard_cli.output import json_fmt, sarif
    from driftguard_cli.scanner.autofix import apply_autofixes_to_directory
    from driftguard_cli.scanner.blast_radius import BlastRadiusSummary
    from driftguard_cli.scanner.engine import ScanResult, scan_directory
    from driftguard_cli.scanner.policy_config import evaluate_policy_gate, load_policy_config

    target_paths = paths if paths else [Path(".")]
    for p in target_paths:
        if not p.exists():
            err_console.print(f"[red]Error:[/red] path does not exist: {p}")
            raise typer.Exit(code=2)
        if not p.is_dir():
            err_console.print(f"[red]Error:[/red] path is not a directory: {p}")
            raise typer.Exit(code=2)

    primary_path = target_paths[0]
    policy_cfg = load_policy_config(primary_path)

    async def _scan_all() -> tuple[ScanResult, list[dict[str, object]]]:
        combined = ScanResult(directory=", ".join(str(p) for p in target_paths))
        actions: list[dict[str, object]] = []
        merged_nodes: list[dict] = []
        merged_edges: list[dict[str, str]] = []
        merged_roots: list[str] = []
        affected_deps = 0
        max_br_score = 0

        for p in target_paths:
            cfg = load_policy_config(p) if load_policy_config(p).is_active else policy_cfg
            sub = await scan_directory(p, policy_config=cfg)
            if fix:
                acts = apply_autofixes_to_directory(p, sub.findings, dry_run=dry_run)
                actions.extend(acts)
                if not dry_run and acts:
                    sub = await scan_directory(p, policy_config=cfg)
            combined.findings.extend(sub.findings)
            combined.files_scanned += sub.files_scanned
            combined.tf_files += sub.tf_files
            combined.k8s_files += sub.k8s_files
            combined.gha_files += sub.gha_files
            combined.errors.extend(sub.errors)
            combined.policy_config_applied = combined.policy_config_applied or sub.policy_config_applied
            merged_nodes.extend(sub.blast_radius.nodes)
            merged_edges.extend(sub.blast_radius.edges)
            for r in sub.blast_radius.high_impact_roots:
                if r not in merged_roots:
                    merged_roots.append(r)
            affected_deps += sub.blast_radius.affected_dependents
            max_br_score = max(max_br_score, sub.blast_radius.blast_radius_score)

        combined.blast_radius = BlastRadiusSummary(
            nodes=merged_nodes,
            edges=merged_edges,
            high_impact_roots=merged_roots,
            affected_dependents=affected_deps,
            blast_radius_score=max_br_score,
        )
        return combined, actions

    result, autofix_actions = asyncio.run(_scan_all())
    path_label = ", ".join(str(p) for p in target_paths)

    sev_order = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
    min_sev_val = sev_order.get(min_severity.lower(), 0)
    if min_sev_val > 0:
        result.findings = [f for f in result.findings if sev_order.get(str(f.severity).lower(), 0) >= min_sev_val]

    if output == OutputFormat.JSON:
        data = json_fmt.scan_to_dict(result)
        if fix:
            data["autofix"] = {"dry_run": dry_run, "changes": autofix_actions}
        print(json_fmt.dump(data))
    elif output == OutputFormat.SARIF:
        sarif_doc = sarif.to_sarif(result)
        print(sarif.dump(sarif_doc))
    else:
        if fix and autofix_actions:
            mode_label = "DRY-RUN PREVIEW" if dry_run else "APPLIED"
            console.print(f"\n[bold cyan]Autofix ({mode_label}):[/bold cyan] {len(autofix_actions)} file(s)")
            for item in autofix_actions:
                console.print(f"  • [bold]{item['file']}[/bold] ({', '.join(item['rules_fixed'])})")  # type: ignore[arg-type]
                if dry_run:
                    for patch in item.get("patches", []):  # type: ignore[attr-defined]
                        console.print(f"[dim]{patch}[/dim]")
        out_console.print_scan_result(result, path_label, verbose=verbose)

    effective_fail_on = fail_on or policy_cfg.fail_on
    if effective_fail_on:
        fail_sev = sev_order.get(effective_fail_on.lower(), 3)
        has_blocker = any(sev_order.get(str(f.severity).lower(), 0) >= fail_sev for f in result.findings)
        if has_blocker:
            if output == OutputFormat.TABLE:
                err_console.print(
                    f"\n[bold red]✗ Failing: findings at or above '{effective_fail_on}' severity found.[/bold red]"
                )
            raise typer.Exit(code=1)

    if policy_cfg.max_blast_radius is not None:
        gate_eval = evaluate_policy_gate(result, policy_cfg)
        if not gate_eval["passed"]:
            if output == OutputFormat.TABLE:
                for v in gate_eval["violations"]:
                    err_console.print(f"\n[bold red]✗ Policy violation: {v}[/bold red]")
            raise typer.Exit(code=1)


@app.command()
def check(
    path: Annotated[
        Path,
        typer.Argument(help="Directory to scan."),
    ] = Path("."),
    severity: Annotated[
        str,
        typer.Option("--severity", "-s", help="Severity threshold that causes a non-zero exit."),
    ] = "high",
    output: Annotated[OutputFormat, typer.Option("-o", "--output")] = OutputFormat.TABLE,
) -> None:
    """Scan and exit non-zero if findings meet the severity threshold."""
    from driftguard_cli.output import console as out_console
    from driftguard_cli.output import json_fmt
    from driftguard_cli.scanner.engine import scan_directory
    from driftguard_cli.scanner.policy_config import load_policy_config

    if not path.exists() or not path.is_dir():
        err_console.print(f"[red]Error:[/red] {path} is not a valid directory")
        raise typer.Exit(code=2)

    policy_cfg = load_policy_config(path)
    result = asyncio.run(scan_directory(path, policy_config=policy_cfg))

    sev_order = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
    effective_sev = policy_cfg.fail_on or severity
    threshold = sev_order.get(effective_sev.lower(), 3)

    blocking = [f for f in result.findings if sev_order.get(str(f.severity).lower(), 0) >= threshold]

    if output == OutputFormat.JSON:
        data = json_fmt.scan_to_dict(result)
        data["check"] = {
            "severity_threshold": effective_sev,
            "blocking_count": len(blocking),
            "passed": len(blocking) == 0,
        }
        print(json_fmt.dump(data))
    else:
        out_console.print_scan_result(result, str(path))

    if blocking:
        if output == OutputFormat.TABLE:
            err_console.print(
                f"\n[bold red]✗ {len(blocking)} blocking finding(s) at '{effective_sev}' or above.[/bold red]"
            )
        raise typer.Exit(code=1)
    elif output == OutputFormat.TABLE:
        console.print(f"\n[bold green]✓ No findings at '{effective_sev}' or above. Safe to merge.[/bold green]")


@app.command()
def analyze(
    plan_file: Annotated[
        Path,
        typer.Argument(help="Terraform plan JSON file (output of `terraform show -json plan.out > plan.json`)."),
    ],
    output: Annotated[OutputFormat, typer.Option("-o", "--output")] = OutputFormat.TABLE,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Show risk factors.")] = False,
    fail_on: Annotated[
        str | None,
        typer.Option("--fail-on", help="Exit 1 if risk level meets threshold (low/medium/high/critical)."),
    ] = None,
) -> None:
    """Analyse a Terraform/OpenTofu plan JSON for deterministic risk and blast radius."""
    from driftguard_cli.output import console as out_console
    from driftguard_cli.output import json_fmt
    from driftguard_cli.plan import parse_plan

    if not plan_file.exists():
        err_console.print(f"[red]Error:[/red] file not found: {plan_file}")
        raise typer.Exit(code=2)

    try:
        summary = parse_plan(plan_file)
    except Exception as exc:
        err_console.print(f"[red]Error parsing plan:[/red] {exc}")
        raise typer.Exit(code=2) from exc

    if output == OutputFormat.JSON:
        data = json_fmt.plan_to_dict(summary)
        print(json_fmt.dump(data))
    elif output == OutputFormat.SARIF:
        err_console.print("[yellow]SARIF output is not supported for plan analysis (use 'dg scan' for SARIF).[/yellow]")
        raise typer.Exit(code=2)
    else:
        out_console.print_plan_summary(summary, verbose=verbose)

    if fail_on:
        level_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
        threshold = level_order.get(fail_on.lower(), 2)
        actual = level_order.get(summary.risk_level, 0)
        if actual >= threshold:
            if output == OutputFormat.TABLE:
                err_console.print(
                    f"\n[bold red]✗ Risk level '{summary.risk_level}' >= threshold '{fail_on}'.[/bold red]"
                )
            raise typer.Exit(code=1)


@app.command()
def rules(
    category: Annotated[
        str | None,
        typer.Option(
            "--category",
            "-c",
            help="Filter by category (terraform/kubernetes/github_actions/prompt_injection).",
        ),
    ] = None,
    output: Annotated[OutputFormat, typer.Option("-o", "--output")] = OutputFormat.TABLE,
) -> None:
    """List all built-in security rules and regulatory mappings."""
    import json as _json

    from rich import box
    from rich.table import Table

    _rules = _get_all_rules()

    if category:
        _rules = [r for r in _rules if r["category"].lower() == category.lower()]

    if output == OutputFormat.JSON:
        print(_json.dumps(_rules, indent=2))
        return

    table = Table(box=box.ROUNDED, show_header=True, header_style="bold", title="[bold]DriftGuard Rules[/bold]")
    table.add_column("Rule ID", width=12, no_wrap=True)
    table.add_column("Category", width=16)
    table.add_column("Severity", width=10)
    table.add_column("Title")

    for r in _rules:
        sev = r["severity"].lower()
        table.add_row(
            typer.style(r["id"], fg=typer.colors.CYAN),
            r["category"],
            typer.style(sev.upper(), fg=_sev_to_typer_colour(sev)),
            r["title"],
        )

    console.print(table)
    console.print(f"\n[dim]{len(_rules)} rules total[/dim]")


@app.command()
def mcp() -> None:
    """Start DriftGuard Model Context Protocol (MCP) server over stdio for AI coding agents."""
    from driftguard_cli.mcp_server import serve_stdio

    serve_stdio()


def _sev_to_typer_colour(sev: str) -> str:
    return {"critical": "red", "high": "red", "medium": "yellow", "low": "cyan"}.get(sev, "white")


def _get_all_rules() -> list[dict]:
    from driftguard_cli.scanner.rules.registry import get_all_rules

    return get_all_rules()


if __name__ == "__main__":
    app()

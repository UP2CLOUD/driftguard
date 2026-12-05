"""GitHub Actions workflow static analysis rules (GHA001–GHA008)."""

from __future__ import annotations

import re
from pathlib import Path

from ..engine import Category, ScanFinding, Severity
from .registry import rule_docs_url

_UNPINNED_ACTION = re.compile(
    r"uses:\s+([a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+)@(?![\da-f]{40}\b)([^#\s]+)",
    re.MULTILINE,
)
_UNSECURE_COMMANDS = re.compile(r"ACTIONS_ALLOW_UNSECURE_COMMANDS\s*:\s*true", re.IGNORECASE)
_SECRET_IN_RUN = re.compile(r"\$\{\{\s*(?:secrets\.[\w-]+|github\.token)\s*\}\}")
_UNTRUSTED_IF = re.compile(
    r"if:\s*[^\n]*\$\{\{\s*github\.event\.(issue|pull_request|comment)\.\w+",
    re.MULTILINE,
)
_SCRIPT_INJECTION = re.compile(
    r"\$\{\{\s*github\.event\.(issue|pull_request|comment)\.(title|body|head\.ref|head\.label)\s*\}\}"
)
_CURL_BASH = re.compile(r"curl\s+.+\|\s*(bash|sh)\b", re.IGNORECASE)
_PR_TARGET = re.compile(r"pull_request_target", re.MULTILINE)
_PERMISSIONS_KEY = re.compile(r"^permissions:", re.MULTILINE)


def scan_gha_files(files: list[Path], root: Path) -> list[ScanFinding]:
    findings: list[ScanFinding] = []
    for f in files:
        try:
            content = f.read_text(errors="replace")
            rel = str(f.relative_to(root))
            findings.extend(_scan_single(content, rel))
        except Exception:  # noqa: S110
            pass
    return findings


def _scan_single(content: str, rel_path: str) -> list[ScanFinding]:
    findings: list[ScanFinding] = []
    if "on:" not in content and "jobs:" not in content:
        return findings

    for match in _UNPINNED_ACTION.finditer(content):
        line = content[: match.start()].count("\n") + 1
        action = match.group(1)
        ref = match.group(2)
        findings.append(
            ScanFinding(
                rule_id="GHA001",
                severity=Severity.HIGH,
                category=Category.GITHUB_ACTIONS,
                title=f"Unpinned action: {action}@{ref}",
                message=(
                    f"Action {action}@{ref} uses a mutable ref. "
                    "A compromised upstream action can run arbitrary code in your CI."
                ),
                file=rel_path,
                line=line,
                resource=action,
                suggestion=f"Pin to a commit SHA: uses: {action}@<full-sha>",
                docs_url=rule_docs_url("GHA001"),
                controls=["supply_chain", "change_management"],
            )
        )

    for match in _UNSECURE_COMMANDS.finditer(content):
        line = content[: match.start()].count("\n") + 1
        findings.append(
            ScanFinding(
                rule_id="GHA002",
                severity=Severity.CRITICAL,
                category=Category.GITHUB_ACTIONS,
                title="ACTIONS_ALLOW_UNSECURE_COMMANDS enabled",
                message="Allows deprecated set-env and add-path commands which can modify environment variables.",
                file=rel_path,
                line=line,
                suggestion="Remove this environment variable. Use modern outputs syntax instead.",
                docs_url=rule_docs_url("GHA002"),
                controls=["change_management"],
            )
        )

    for match in _SCRIPT_INJECTION.finditer(content):
        before = content[: match.start()]
        last_run = before.rfind("run:")
        last_env = before.rfind("env:")
        if last_env > last_run:
            continue
        line = content[: match.start()].count("\n") + 1
        findings.append(
            ScanFinding(
                rule_id="GHA003",
                severity=Severity.CRITICAL,
                category=Category.GITHUB_ACTIONS,
                title="Script injection via github.event interpolation",
                message=(
                    "Direct interpolation of untrusted input in run step. "
                    "An attacker can inject arbitrary shell commands via PR title/body."
                ),
                file=rel_path,
                line=line,
                suggestion=(
                    "Use an intermediate env var: MY_VAR: ${{ github.event.pull_request.title }}, "
                    "then reference $MY_VAR in run"
                ),
                docs_url=rule_docs_url("GHA003"),
                controls=["injection_prevention"],
            )
        )

    if not _PERMISSIONS_KEY.search(content):
        findings.append(
            ScanFinding(
                rule_id="GHA004",
                severity=Severity.MEDIUM,
                category=Category.GITHUB_ACTIONS,
                title="Workflow missing explicit permissions",
                message="No permissions: block defined. Defaults to write-all which grants broad repository access.",
                file=rel_path,
                line=1,
                suggestion="Add permissions: at workflow or job level. Use read-all minimum.",
                docs_url=rule_docs_url("GHA004"),
                controls=["least_privilege", "access_control"],
            )
        )

    if _PR_TARGET.search(content) and "actions/checkout" in content:
        if "github.event.pull_request.head" in content:
            line = next(
                (content[: m.start()].count("\n") + 1 for m in [_PR_TARGET.search(content)] if m),
                1,
            )
            findings.append(
                ScanFinding(
                    rule_id="GHA005",
                    severity=Severity.CRITICAL,
                    category=Category.GITHUB_ACTIONS,
                    title="pull_request_target with unsafe checkout",
                    message=(
                        "Checking out the PR head with pull_request_target runs untrusted code "
                        "with repository write access and secrets."
                    ),
                    file=rel_path,
                    line=line,
                    suggestion="Use pull_request instead, or check out a specific safe ref.",
                    docs_url=rule_docs_url("GHA005"),
                    controls=["supply_chain", "access_control"],
                )
            )

    for match in _CURL_BASH.finditer(content):
        line = content[: match.start()].count("\n") + 1
        findings.append(
            ScanFinding(
                rule_id="GHA007",
                severity=Severity.HIGH,
                category=Category.GITHUB_ACTIONS,
                title="Remote script execution via curl | bash",
                message="Executing remote scripts directly is a supply chain attack vector.",
                file=rel_path,
                line=line,
                suggestion="Download the script, verify its checksum, then execute it separately.",
                docs_url=rule_docs_url("GHA007"),
                controls=["supply_chain"],
            )
        )

    file_lines = content.splitlines()
    for match in _SECRET_IN_RUN.finditer(content):
        match_line_idx = content[: match.start()].count("\n")
        if match_line_idx >= len(file_lines):
            continue
        match_line = file_lines[match_line_idx]

        last_newline = content.rfind("\n", 0, match.start())
        text_before_match_on_line = content[last_newline + 1 : match.start()]
        norm = text_before_match_on_line.lstrip().lstrip("-").lstrip()
        if norm.startswith("run:"):
            in_run = True
        else:
            match_indent = len(match_line) - len(match_line.lstrip())
            in_run = False
            for i in range(match_line_idx - 1, -1, -1):
                ln = file_lines[i]
                stripped = ln.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                ln_indent = len(ln) - len(ln.lstrip())
                if ln_indent >= match_indent:
                    continue
                key = stripped.lstrip("-").lstrip()
                in_run = key.startswith("run:")
                break

        if not in_run:
            continue

        line = match_line_idx + 1
        findings.append(
            ScanFinding(
                rule_id="GHA006",
                severity=Severity.HIGH,
                category=Category.GITHUB_ACTIONS,
                title="Secret directly interpolated in run step",
                message="Direct ${{ secrets.* }} in run step may be leaked via debug logs or set-output abuse.",
                file=rel_path,
                line=line,
                suggestion=(
                    "Assign to an env var first: env: MY_SECRET: ${{ secrets.MY_SECRET }}, then use $MY_SECRET in run:"
                ),
                docs_url=rule_docs_url("GHA006"),
                controls=["secrets_management", "least_privilege"],
            )
        )

    for match in _UNTRUSTED_IF.finditer(content):
        line = content[: match.start()].count("\n") + 1
        findings.append(
            ScanFinding(
                rule_id="GHA008",
                severity=Severity.MEDIUM,
                category=Category.GITHUB_ACTIONS,
                title="Untrusted event data in if: condition",
                message=(
                    "github.event.* user-controlled data used in if: condition. "
                    "An attacker can manipulate PR/issue content to influence workflow control flow."
                ),
                file=rel_path,
                line=line,
                suggestion=(
                    "Validate or sanitize the value before using it in conditions; "
                    "prefer github.actor or other non-user-controlled fields."
                ),
                docs_url=rule_docs_url("GHA008"),
                controls=["injection_prevention", "access_control"],
            )
        )

    return findings

"""Deterministic IaC Autofix Engine — generates line-exact patches & GitHub suggestion blocks."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .engine import ScanFinding


def populate_autofixes(findings: list[ScanFinding], file_contents: dict[str, str]) -> None:
    """Attach `autofix_replacement`, `autofix_end_line`, and `autofix_patch` to supported findings."""
    for f in findings:
        content = file_contents.get(f.file)
        if not content or not f.line:
            continue
        lines = content.splitlines()
        if f.line < 1 or f.line > len(lines):
            continue

        fix = _build_line_fix(f, lines)
        if fix is None:
            continue
        start_line, end_line, replacement = fix
        orig_slice = "\n".join(lines[start_line - 1 : end_line])
        if orig_slice == replacement:
            continue

        f.line = start_line
        f.autofix_end_line = end_line
        f.autofix_replacement = replacement
        removed = "\n".join(f"-{ln}" for ln in orig_slice.splitlines())
        added = "\n".join(f"+{ln}" for ln in replacement.splitlines())
        f.autofix_patch = f"@@ -{start_line},{end_line - start_line + 1} +{start_line} @@\n{removed}\n{added}"


def _find_attr_line(lines: list[str], block_start_1based: int, pattern: re.Pattern[str]) -> int | None:
    """Locate 1-based line number of an attribute inside a resource block."""
    depth = 0
    started = False
    for idx in range(block_start_1based - 1, len(lines)):
        ln = lines[idx]
        if pattern.search(ln):
            return idx + 1
        if "{" in ln:
            depth += ln.count("{")
            started = True
        if "}" in ln:
            depth -= ln.count("}")
            if started and depth <= 0:
                break
    return None


def _build_line_fix(f: ScanFinding, lines: list[str]) -> tuple[int, int, str] | None:
    rid = f.rule_id
    line_no = f.line or 1
    raw_line = lines[line_no - 1]
    indent = raw_line[: len(raw_line) - len(raw_line.lstrip())]

    if rid == "TF003":
        target = _find_attr_line(lines, line_no, re.compile(r"^\s*force_destroy\s*=\s*true\b", re.IGNORECASE))
        if target:
            orig = lines[target - 1]
            return target, target, re.sub(r"=\s*true\b", "= false", orig, flags=re.IGNORECASE)

    elif rid == "TF004":
        target = _find_attr_line(lines, line_no, re.compile(r"^\s*skip_final_snapshot\s*=\s*true\b", re.IGNORECASE))
        if target:
            orig = lines[target - 1]
            return target, target, re.sub(r"=\s*true\b", "= false", orig, flags=re.IGNORECASE)

    elif rid == "TF005":
        # Insert deletion_protection = true right after resource header line
        if "{" in raw_line:
            inner_indent = indent + "  "
            return line_no, line_no, f"{raw_line}\n{inner_indent}deletion_protection = true"

    elif rid == "TF007":
        if "0.0.0.0/0" in raw_line:
            return line_no, line_no, raw_line.replace("0.0.0.0/0", "10.0.0.0/8")

    elif rid == "TF008":
        target = _find_attr_line(lines, line_no, re.compile(r"^\s*deletion_window_in_days\s*=\s*\d+"))
        if target:
            orig = lines[target - 1]
            return target, target, re.sub(r"=\s*\d+", "= 30", orig)

    elif rid == "TF010":
        target = _find_attr_line(lines, line_no, re.compile(r"^\s*encrypted\s*=\s*false\b", re.IGNORECASE))
        if target:
            orig = lines[target - 1]
            return target, target, re.sub(r"=\s*false\b", "= true", orig, flags=re.IGNORECASE)
        if "{" in raw_line:
            inner_indent = indent + "  "
            return line_no, line_no, f"{raw_line}\n{inner_indent}encrypted = true"

    elif rid == "TF013":
        if "acl" in raw_line and "public" in raw_line.lower():
            return line_no, line_no, re.sub(r'"public[^"]*"', '"private"', raw_line, flags=re.IGNORECASE)

    elif rid == "TF014":
        target = _find_attr_line(lines, line_no, re.compile(r"^\s*publicly_accessible\s*=\s*true\b", re.IGNORECASE))
        if target:
            orig = lines[target - 1]
            return target, target, re.sub(r"=\s*true\b", "= false", orig, flags=re.IGNORECASE)

    elif rid == "TF019":
        target = _find_attr_line(
            lines, line_no, re.compile(r"^\s*allow_nested_items_to_be_public\s*=\s*true\b", re.IGNORECASE)
        )
        if target:
            orig = lines[target - 1]
            return target, target, re.sub(r"=\s*true\b", "= false", orig, flags=re.IGNORECASE)

    elif rid == "K8S001":
        for idx, ln in enumerate(lines):
            if re.search(r"^\s*privileged:\s*true\b", ln):
                return idx + 1, idx + 1, re.sub(r"privileged:\s*true\b", "privileged: false", ln)

    elif rid == "K8S005":
        for idx, ln in enumerate(lines):
            if re.search(r"^\s*allowPrivilegeEscalation:\s*true\b", ln):
                return (
                    idx + 1,
                    idx + 1,
                    re.sub(r"allowPrivilegeEscalation:\s*true\b", "allowPrivilegeEscalation: false", ln),
                )

    elif rid == "GHA002":
        if "ACTIONS_ALLOW_UNSECURE_COMMANDS" in raw_line:
            return line_no, line_no, re.sub(r":\s*true\b", ": false", raw_line, flags=re.IGNORECASE)

    elif rid == "GHA004":
        return 1, 1, f"permissions:\n  contents: read\n\n{lines[0]}"

    return None


def apply_autofixes_to_directory(
    root: Path,
    findings: list[ScanFinding],
    *,
    dry_run: bool = True,
) -> list[dict[str, object]]:
    """Apply non-overlapping deterministic autofixes to files under `root`."""
    by_file: dict[str, list[ScanFinding]] = {}
    for f in findings:
        if f.autofix_replacement is not None and f.line is not None:
            by_file.setdefault(f.file, []).append(f)

    applied: list[dict[str, object]] = []
    for rel_file, f_list in sorted(by_file.items()):
        target_path = root / rel_file
        if not target_path.is_file():
            continue
        orig_text = target_path.read_text(errors="replace")
        trailing_nl = orig_text.endswith("\n")
        lines = orig_text.splitlines()

        # Apply bottom-up so line offsets stay valid; skip overlapping ranges
        candidates = sorted(
            f_list,
            key=lambda x: (x.line or 0, x.autofix_end_line or x.line or 0),
            reverse=True,
        )
        occupied: set[int] = set()
        file_patches: list[str] = []
        rules_fixed: list[str] = []

        for f in candidates:
            start = f.line or 1
            end = f.autofix_end_line or start
            span = set(range(start, end + 1))
            if span & occupied or start < 1 or end > len(lines):
                continue
            occupied.update(span)
            rep_lines = (f.autofix_replacement or "").splitlines()
            lines[start - 1 : end] = rep_lines
            if f.autofix_patch:
                file_patches.append(f.autofix_patch)
            rules_fixed.append(f.rule_id)

        if rules_fixed:
            new_text = "\n".join(lines) + ("\n" if trailing_nl else "")
            if not dry_run:
                target_path.write_text(new_text)
            applied.append(
                {
                    "file": rel_file,
                    "rules_fixed": list(reversed(rules_fixed)),
                    "dry_run": dry_run,
                    "patches": list(reversed(file_patches)),
                }
            )
    return applied

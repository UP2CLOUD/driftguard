"""Kubernetes YAML static analysis rules (K8S001–K8S010)."""

from __future__ import annotations

import re
from pathlib import Path

from ..engine import Category, ScanFinding, Severity
from .registry import rule_docs_url

_K8S_KINDS = {"Deployment", "DaemonSet", "StatefulSet", "Pod", "Job", "CronJob", "ReplicaSet"}


def scan_k8s_files(files: list[Path], root: Path) -> list[ScanFinding]:
    findings: list[ScanFinding] = []
    for f in files:
        try:
            content = f.read_text(errors="replace")
            rel = str(f.relative_to(root))
            findings.extend(_scan_single(content, rel))
        except Exception:  # noqa: S110
            pass
    return findings


def _find_yaml_line(content: str, pattern: str) -> int | None:
    m = re.search(pattern, content, re.MULTILINE)
    return content[: m.start()].count("\n") + 1 if m else None


def _scan_single(content: str, rel_path: str) -> list[ScanFinding]:
    findings: list[ScanFinding] = []
    if not _is_k8s_manifest(content):
        return findings

    try:
        import yaml

        docs = list(yaml.safe_load_all(content))
    except Exception:
        return findings

    for doc in docs:
        if not isinstance(doc, dict):
            continue
        kind = doc.get("kind", "")
        if kind not in _K8S_KINDS:
            continue

        metadata = doc.get("metadata")
        name = metadata.get("name", "unnamed") if isinstance(metadata, dict) else "unnamed"
        resource = f"{kind}/{name}"
        spec = _extract_pod_spec(doc)
        if not spec:
            continue

        containers = []
        for key in ("containers", "initContainers"):
            val = spec.get(key)
            if isinstance(val, list):
                containers.extend([c for c in val if isinstance(c, dict)])

        if spec.get("hostPID"):
            findings.append(
                ScanFinding(
                    rule_id="K8S003",
                    severity=Severity.CRITICAL,
                    category=Category.KUBERNETES,
                    title="hostPID enabled",
                    message=f"{resource}: hostPID=true allows container to see all host processes.",
                    file=rel_path,
                    line=_find_yaml_line(content, r"^\s*hostPID\s*:"),
                    resource=resource,
                    suggestion="Remove hostPID: true unless absolutely required",
                    docs_url=rule_docs_url("K8S003"),
                    controls=["container_isolation"],
                )
            )

        if spec.get("hostNetwork"):
            findings.append(
                ScanFinding(
                    rule_id="K8S003",
                    severity=Severity.HIGH,
                    category=Category.KUBERNETES,
                    title="hostNetwork enabled",
                    message=f"{resource}: hostNetwork=true shares the host network namespace.",
                    file=rel_path,
                    line=_find_yaml_line(content, r"^\s*hostNetwork\s*:"),
                    resource=resource,
                    suggestion="Remove hostNetwork: true",
                    docs_url=rule_docs_url("K8S003"),
                    controls=["network_exposure"],
                )
            )

        for container in containers:
            cname = container.get("name", "unknown")
            sc = container.get("securityContext") if isinstance(container.get("securityContext"), dict) else {}

            if "securityContext" not in container:
                findings.append(
                    ScanFinding(
                        rule_id="K8S008",
                        severity=Severity.MEDIUM,
                        category=Category.KUBERNETES,
                        title="Container missing securityContext",
                        message=(
                            f"{resource}/{cname}: No securityContext defined. Runs with default (permissive) settings."
                        ),
                        file=rel_path,
                        line=_find_yaml_line(content, rf"^\s*-?\s*name:\s*['\"]?{re.escape(str(cname))}['\"]?"),
                        resource=f"{resource}/{cname}",
                        suggestion=(
                            "Add securityContext with runAsNonRoot, readOnlyRootFilesystem, "
                            "and allowPrivilegeEscalation: false"
                        ),
                        docs_url=rule_docs_url("K8S008"),
                        controls=["container_isolation", "least_privilege"],
                    )
                )

            caps = sc.get("capabilities") if isinstance(sc.get("capabilities"), dict) else {}
            if "ALL" in (caps.get("add") or []):
                findings.append(
                    ScanFinding(
                        rule_id="K8S010",
                        severity=Severity.CRITICAL,
                        category=Category.KUBERNETES,
                        title="Container granted ALL capabilities",
                        message=f"{resource}/{cname}: capabilities.add includes ALL — equivalent to root on the host.",
                        file=rel_path,
                        line=_find_yaml_line(content, r"^\s*capabilities\s*:"),
                        resource=f"{resource}/{cname}",
                        suggestion="Remove ALL from capabilities.add. Grant only the specific capabilities required.",
                        docs_url=rule_docs_url("K8S010"),
                        controls=["container_isolation", "least_privilege"],
                    )
                )

            if sc.get("privileged"):
                findings.append(
                    ScanFinding(
                        rule_id="K8S001",
                        severity=Severity.CRITICAL,
                        category=Category.KUBERNETES,
                        title="Privileged container",
                        message=f"{resource}/{cname}: privileged=true gives container root access to host.",
                        file=rel_path,
                        line=_find_yaml_line(content, r"^\s*privileged\s*:\s*true"),
                        resource=f"{resource}/{cname}",
                        suggestion="Remove privileged: true. Use specific capabilities instead.",
                        docs_url=rule_docs_url("K8S001"),
                        controls=["container_isolation", "least_privilege"],
                    )
                )

            if sc.get("allowPrivilegeEscalation", True):
                findings.append(
                    ScanFinding(
                        rule_id="K8S005",
                        severity=Severity.HIGH,
                        category=Category.KUBERNETES,
                        title="allowPrivilegeEscalation not disabled",
                        message=f"{resource}/{cname}: allowPrivilegeEscalation not explicitly set to false.",
                        file=rel_path,
                        line=_find_yaml_line(content, r"^\s*allowPrivilegeEscalation\s*:")
                        or _find_yaml_line(content, rf"^\s*-?\s*name:\s*['\"]?{re.escape(str(cname))}['\"]?"),
                        resource=f"{resource}/{cname}",
                        suggestion="Add allowPrivilegeEscalation: false to securityContext",
                        docs_url=rule_docs_url("K8S005"),
                        controls=["least_privilege"],
                    )
                )

            if not sc.get("runAsNonRoot") and not sc.get("runAsUser"):
                findings.append(
                    ScanFinding(
                        rule_id="K8S004",
                        severity=Severity.MEDIUM,
                        category=Category.KUBERNETES,
                        title="Container may run as root",
                        message=f"{resource}/{cname}: runAsNonRoot not set. Container may run as UID 0.",
                        file=rel_path,
                        line=_find_yaml_line(content, rf"^\s*-?\s*name:\s*['\"]?{re.escape(str(cname))}['\"]?"),
                        resource=f"{resource}/{cname}",
                        suggestion="Add runAsNonRoot: true or runAsUser: 1000 to securityContext",
                        docs_url=rule_docs_url("K8S004"),
                        controls=["container_isolation"],
                    )
                )

            if not sc.get("readOnlyRootFilesystem"):
                findings.append(
                    ScanFinding(
                        rule_id="K8S009",
                        severity=Severity.LOW,
                        category=Category.KUBERNETES,
                        title="Root filesystem is writable",
                        message=f"{resource}/{cname}: readOnlyRootFilesystem not set.",
                        file=rel_path,
                        line=_find_yaml_line(content, rf"^\s*-?\s*name:\s*['\"]?{re.escape(str(cname))}['\"]?"),
                        resource=f"{resource}/{cname}",
                        suggestion="Add readOnlyRootFilesystem: true and use emptyDir for writable paths",
                        docs_url=rule_docs_url("K8S009"),
                        controls=["container_isolation"],
                    )
                )

            resources = container.get("resources") if isinstance(container.get("resources"), dict) else {}
            limits = resources.get("limits") if isinstance(resources.get("limits"), dict) else {}
            if not limits.get("cpu") or not limits.get("memory"):
                findings.append(
                    ScanFinding(
                        rule_id="K8S002",
                        severity=Severity.MEDIUM,
                        category=Category.KUBERNETES,
                        title="Missing resource limits",
                        message=f"{resource}/{cname}: CPU or memory limits not set. Risk of resource starvation.",
                        file=rel_path,
                        line=_find_yaml_line(content, rf"^\s*-?\s*name:\s*['\"]?{re.escape(str(cname))}['\"]?"),
                        resource=f"{resource}/{cname}",
                        suggestion="Add resources.limits.cpu and resources.limits.memory",
                        docs_url=rule_docs_url("K8S002"),
                        controls=["resource_management"],
                    )
                )

            image = str(container.get("image", ""))
            if image.endswith(":latest") or (image and ":" not in image.split("/")[-1] and "@" not in image):
                findings.append(
                    ScanFinding(
                        rule_id="K8S006",
                        severity=Severity.MEDIUM,
                        category=Category.KUBERNETES,
                        title="Image using :latest or untagged",
                        message=f"{resource}/{cname}: image='{image}' — latest tag prevents reproducible deployments.",
                        file=rel_path,
                        line=_find_yaml_line(content, rf"image:\s*['\"]?{re.escape(image)}['\"]?"),
                        resource=f"{resource}/{cname}",
                        suggestion="Pin to a specific tag or digest: image: my-app:1.2.3 or @sha256:...",
                        docs_url=rule_docs_url("K8S006"),
                        controls=["vulnerability_management"],
                    )
                )

            if container in (spec.get("containers") or []):
                if not container.get("readinessProbe"):
                    findings.append(
                        ScanFinding(
                            rule_id="K8S007",
                            severity=Severity.LOW,
                            category=Category.KUBERNETES,
                            title="Missing readinessProbe",
                            message=f"{resource}/{cname}: No readinessProbe. Traffic may route to unready pods.",
                            file=rel_path,
                            line=_find_yaml_line(content, rf"^\s*-?\s*name:\s*['\"]?{re.escape(str(cname))}['\"]?"),
                            resource=f"{resource}/{cname}",
                            suggestion="Add a readinessProbe with httpGet, exec, or tcpSocket",
                            docs_url=rule_docs_url("K8S007"),
                            controls=["container_isolation"],
                        )
                    )

    return findings


def _extract_pod_spec(doc: dict) -> dict | None:
    if not isinstance(doc, dict):
        return None
    kind = doc.get("kind", "")
    spec = doc.get("spec")
    if not isinstance(spec, dict):
        return None

    if kind == "Pod":
        return spec
    if kind in ("Deployment", "DaemonSet", "StatefulSet", "ReplicaSet", "Job"):
        template = spec.get("template")
        if isinstance(template, dict):
            pod_spec = template.get("spec")
            if isinstance(pod_spec, dict):
                return pod_spec
    if kind == "CronJob":
        job_template = spec.get("jobTemplate")
        if isinstance(job_template, dict):
            job_spec = job_template.get("spec")
            if isinstance(job_spec, dict):
                template = job_spec.get("template")
                if isinstance(template, dict):
                    pod_spec = template.get("spec")
                    if isinstance(pod_spec, dict):
                        return pod_spec
    return None


def _is_k8s_manifest(content: str) -> bool:
    return bool(re.search(r"^kind:\s+\w+", content, re.MULTILINE) and re.search(r"^apiVersion:", content, re.MULTILINE))

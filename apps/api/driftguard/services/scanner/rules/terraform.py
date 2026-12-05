"""Terraform & OpenTofu (.tf / .tofu) AST + Fallback Security Scanner.

Uses `python-hcl2` AST parsing (with quote-aware block/regex fallback for partial
or syntactically broken snippets) across AWS, GCP, Azure, and module supply-chain:
  TF001 - Wildcard IAM policy resource (*) [JSON, heredoc, jsonencode AST, policy_document]
  TF002 - S3 bucket missing public access block (cross-file aware)
  TF003 - force_destroy on storage resources
  TF004 - RDS skip_final_snapshot
  TF005 - RDS missing deletion_protection
  TF006 - Plaintext secrets in resource arguments
  TF007 - Security group open to world (0.0.0.0/0 or ::/0, scalar or list)
  TF008 - KMS key scheduled deletion window < 7 days
  TF009 - Missing provider version constraints
  TF010 - EBS volume / instance not encrypted at rest
  TF011 - Lambda function missing reserved_concurrent_executions
  TF012 - IAM wildcard action (*) [JSON, heredoc, jsonencode AST, policy_document]
  TF013 - S3 bucket ACL public
  TF014 - RDS publicly_accessible = true
  TF015 - Secrets Manager missing rotation
  TF016 - GCP GCS bucket IAM grants allUsers / allAuthenticatedUsers
  TF017 - GCP compute firewall allows ingress from 0.0.0.0/0
  TF018 - GCP Cloud SQL public IPv4 without SSL enforcement
  TF019 - Azure Storage Account allows public blob access
  TF020 - Azure NSG rule allows unrestricted inbound traffic
  TF021 - Terraform module source uses unpinned / mutable Git branch
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..engine import Category, ScanFinding, Severity
from .registry import rule_docs_url

_RE_RESOURCE = re.compile(r'^\s*resource\s+"([^"]+)"\s+"([^"]+)"', re.MULTILINE)
_RE_DATA = re.compile(r'^\s*data\s+"([^"]+)"\s+"([^"]+)"', re.MULTILINE)
_RE_MODULE = re.compile(r'^\s*module\s+"([^"]+)"\s*\{', re.MULTILINE)
_RESOURCELESS_READONLY_IAM_RE = re.compile(
    r"^(?:sts:getcalleridentity|"
    r"(?:ec2|rds|ecs|eks|autoscaling|elasticloadbalancing|cloudfront|route53):describe[a-z0-9*]*|"
    r"lambda:listfunctions|"
    r"cloudwatch:(?:getmetricdata|listmetrics))$",
    re.IGNORECASE,
)
_WILDCARD_IAM = re.compile(
    r'(?:"Resource"\s*:\s*(?:\[\s*)?"\*"|Resource\s*=\s*(?:\[\s*)?"\*"|resources\s*=\s*\[\s*"\*"\s*\])',
    re.IGNORECASE,
)
_ACTION_WILD = re.compile(
    r'(?:"Action"\s*:\s*(?:\[\s*)?"\*"|Action\s*=\s*(?:\[\s*)?"\*"|actions\s*=\s*\[\s*"\*"\s*\])',
    re.IGNORECASE,
)
_DENY_EFFECT = re.compile(r'(?:"Effect"\s*:\s*"Deny"|Effect\s*=\s*"Deny"|effect\s*=\s*"Deny")', re.IGNORECASE)
_PUBLIC_ACL = re.compile(r'acl\s*=\s*"public[^"]*"', re.IGNORECASE)
_ALL_CIDR = re.compile(r'cidr_block[s]?\s*=\s*\[?\s*[^\]\n]*"0\.0\.0\.0/0"[^\]\n]*\]?', re.IGNORECASE)
_ALL_IPV6 = re.compile(r'ipv6_cidr_block[s]?\s*=\s*\[?\s*[^\]\n]*"::/0"[^\]\n]*\]?', re.IGNORECASE)
_PLAINTEXT = re.compile(
    r'^\s*(password|secret|token|api_key|private_key|secret_access_key)\s*=\s*"(?!\$\{)([^"]{4,})"',
    re.IGNORECASE | re.MULTILINE,
)
_PAB_BUCKET_REF = re.compile(r"aws_s3_bucket\.([a-zA-Z0-9_-]+)")
_MUTABLE_GIT_REF = re.compile(
    r"^(?:git::|github\.com/|git@).+?(?:\?ref=(?:main|master|HEAD|latest|develop)\b|(?<!\?ref=)(?:$))",
    re.IGNORECASE,
)


def scan_tf_files(files: list[Path], root: Path) -> list[ScanFinding]:
    """Scan all `.tf` / `.tofu` files with cross-file S3 public-access-block awareness."""
    file_texts: list[tuple[str, str]] = []
    protected_s3_names: set[str] = set()
    has_any_pab_in_repo = False
    has_required_providers_in_repo = False

    for f in files:
        try:
            content = f.read_text(errors="replace")
            rel = str(f.relative_to(root))
            file_texts.append((rel, content))
            if re.search(r"\brequired_providers\s*\{", content):
                has_required_providers_in_repo = True
            for rtype, _rname, body, _line in _extract_resource_blocks(content):
                if rtype == "aws_s3_bucket_public_access_block":
                    has_any_pab_in_repo = True
                    for ref in _PAB_BUCKET_REF.finditer(body):
                        protected_s3_names.add(ref.group(1))
        except Exception:  # noqa: S110
            pass

    findings: list[ScanFinding] = []
    for rel, content in file_texts:
        findings.extend(
            _scan_single(
                content,
                rel,
                protected_s3_buckets=protected_s3_names,
                repo_has_any_pab=has_any_pab_in_repo,
                repo_has_required_providers=has_required_providers_in_repo,
            )
        )
    return findings


def _scan_single(
    content: str,
    rel_path: str,
    *,
    protected_s3_buckets: set[str] | None = None,
    repo_has_any_pab: bool = False,
    repo_has_required_providers: bool = False,
) -> list[ScanFinding]:
    findings: list[ScanFinding] = []
    seen: set[tuple[str, str | None, int | None]] = set()

    def _emit(finding: ScanFinding) -> None:
        if finding.docs_url is None:
            finding.docs_url = rule_docs_url(finding.rule_id)
        key = (finding.rule_id, finding.resource or finding.file, finding.line)
        # Also deduplicate same (rule_id, resource) when resource is explicit
        res_key = (finding.rule_id, finding.resource, None) if finding.resource else None
        if key in seen or (res_key is not None and res_key in seen):
            return
        seen.add(key)
        if res_key is not None:
            seen.add(res_key)
        findings.append(finding)

    ast = _try_hcl2(content)
    resource_blocks = _extract_resource_blocks(content)
    block_lookup: dict[tuple[str, str], tuple[str, int]] = {
        (rt, rn): (body, sline) for rt, rn, body, sline in resource_blocks
    }

    # Build unified list of parsed resources from HCL2 AST (primary) + block fallback
    parsed_resources: list[tuple[str, str, dict[str, Any] | None, str, int]] = []
    seen_res: set[tuple[str, str]] = set()
    if ast and isinstance(ast.get("resource"), list):
        for entry in ast["resource"]:
            if not isinstance(entry, dict):
                continue
            for raw_type, named_map in entry.items():
                rtype = str(raw_type).strip('"')
                if not isinstance(named_map, dict):
                    continue
                for raw_name, attrs in named_map.items():
                    rname = str(raw_name).strip('"')
                    body, sline = block_lookup.get((rtype, rname), ("", 1))
                    seen_res.add((rtype, rname))
                    parsed_resources.append((rtype, rname, attrs if isinstance(attrs, dict) else None, body, sline))

    for rtype, rname, body, sline in resource_blocks:
        if (rtype, rname) not in seen_res:
            parsed_resources.append((rtype, rname, None, body, sline))

    # ── TF001 & TF012: IAM wildcard Resource / Action (AST + jsonencode + heredoc) ──
    ast_has_policy_docs = bool(
        ast
        and isinstance(ast.get("data"), list)
        and any(
            isinstance(e, dict) and any(str(k).strip('"') == "aws_iam_policy_document" for k in e) for e in ast["data"]
        )
    )
    for match in _WILDCARD_IAM.finditer(content):
        line = content[: match.start()].count("\n") + 1
        stmt_window = content[max(0, match.start() - 160) : min(len(content), match.end() + 160)]
        if _DENY_EFFECT.search(stmt_window):
            continue
        resource = _nearest_resource(content, match.start())
        if ast_has_policy_docs and resource and resource.startswith("data.aws_iam_policy_document."):
            continue
        _emit(
            ScanFinding(
                rule_id="TF001",
                severity=Severity.CRITICAL,
                category=Category.IAM,
                title="IAM policy allows all resources (*)",
                message="Resource '*' in IAM policy grants access to ALL resources. Scope down to specific ARNs.",
                file=rel_path,
                line=line,
                resource=resource,
                suggestion='Replace "Resource": "*" with specific ARNs like "arn:aws:s3:::my-bucket/*"',
                controls=["access_control", "least_privilege"],
            )
        )

    for match in _ACTION_WILD.finditer(content):
        line = content[: match.start()].count("\n") + 1
        stmt_window = content[max(0, match.start() - 160) : min(len(content), match.end() + 160)]
        if _DENY_EFFECT.search(stmt_window):
            continue
        resource = _nearest_resource(content, match.start())
        if ast_has_policy_docs and resource and resource.startswith("data.aws_iam_policy_document."):
            continue
        _emit(
            ScanFinding(
                rule_id="TF012",
                severity=Severity.HIGH,
                category=Category.IAM,
                title="IAM policy allows all actions (*)",
                message="Action '*' grants full API access. Use specific actions.",
                file=rel_path,
                line=line,
                resource=resource,
                suggestion='Replace "Action": "*" with specific actions like "s3:GetObject"',
                controls=["access_control", "least_privilege"],
            )
        )

    # Also inspect HCL2 AST `data "aws_iam_policy_document"` blocks statement-by-statement
    if ast and isinstance(ast.get("data"), list):
        for entry in ast["data"]:
            if not isinstance(entry, dict):
                continue
            for raw_dtype, named in entry.items():
                if str(raw_dtype).strip('"') != "aws_iam_policy_document" or not isinstance(named, dict):
                    continue
                for raw_dname, dattrs in named.items():
                    dname = str(raw_dname).strip('"')
                    addr = f"data.aws_iam_policy_document.{dname}"
                    dline = _find_data_line(content, "aws_iam_policy_document", dname)
                    stmts = dattrs.get("statement", []) if isinstance(dattrs, dict) else []
                    if isinstance(stmts, dict):
                        stmts = [stmts]
                    for st in stmts if isinstance(stmts, list) else []:
                        if not isinstance(st, dict):
                            continue
                        if str(st.get("effect", "Allow")).strip('"').lower() == "deny":
                            continue
                        if _contains_star(st.get("resources")) and not _is_resourceless_readonly_actions(
                            st.get("actions")
                        ):
                            _emit(
                                ScanFinding(
                                    rule_id="TF001",
                                    severity=Severity.CRITICAL,
                                    category=Category.IAM,
                                    title="IAM policy allows all resources (*)",
                                    message=f"{addr} grants access to '*' across all resources.",
                                    file=rel_path,
                                    line=dline,
                                    resource=addr,
                                    suggestion="Scope statement.resources to explicit ARNs",
                                    controls=["access_control", "least_privilege"],
                                )
                            )
                        if _contains_star(st.get("actions")):
                            _emit(
                                ScanFinding(
                                    rule_id="TF012",
                                    severity=Severity.HIGH,
                                    category=Category.IAM,
                                    title="IAM policy allows all actions (*)",
                                    message=f"{addr} grants wildcard '*' actions.",
                                    file=rel_path,
                                    line=dline,
                                    resource=addr,
                                    suggestion="Specify explicit least-privilege IAM actions",
                                    controls=["access_control", "least_privilege"],
                                )
                            )

    # ── TF006: Plaintext secrets ──────────────────────────────────────────────
    for match in _PLAINTEXT.finditer(content):
        attr = match.group(1).strip()
        val = match.group(2).strip()
        if "var." in val or "${" in val or val.lower() in ("changeme_placeholder_ref",):
            continue
        line = content[: match.start()].count("\n") + 1
        _emit(
            ScanFinding(
                rule_id="TF006",
                severity=Severity.HIGH,
                category=Category.SECRETS,
                title=f"Potential hardcoded secret: {attr}",
                message=f"Attribute '{attr}' appears to contain a hardcoded secret value.",
                file=rel_path,
                line=line,
                resource=_nearest_resource(content, match.start()),
                suggestion="Use aws_secretsmanager_secret or variable with sensitive=true",
                controls=["secrets_management"],
            )
        )

    # ── TF007: AWS Security Group / Ingress Rule open to 0.0.0.0/0 or ::/0 ────
    if re.search(r'resource\s+"aws_(?:vpc_)?security_group', content):
        for cidr_re, proto_label in ((_ALL_CIDR, "IPv4 (0.0.0.0/0)"), (_ALL_IPV6, "IPv6 (::/0)")):
            for match in cidr_re.finditer(content):
                line = content[: match.start()].count("\n") + 1
                context_lines = content.split("\n")[max(0, line - 6) : line + 4]
                context_str = "\n".join(context_lines).lower()
                resource = _nearest_resource(content, match.start()) or ""
                is_ingress = (
                    "ingress" in context_str
                    or "ingress" in resource
                    or ('type = "ingress"' in context_str or 'type="ingress"' in context_str.replace(" ", ""))
                )
                if is_ingress and "egress" not in content.split("\n")[line - 1].lower():
                    _emit(
                        ScanFinding(
                            rule_id="TF007",
                            severity=Severity.HIGH,
                            category=Category.NETWORK,
                            title=f"Security group open to all {proto_label}",
                            message=f"Ingress rule allows unrestricted traffic from {proto_label}.",
                            file=rel_path,
                            line=line,
                            resource=resource or None,
                            suggestion="Replace 0.0.0.0/0 or ::/0 with specific internal or load-balancer CIDR ranges",
                            controls=["network_exposure", "public_exposure"],
                        )
                    )

    # ── TF013: S3 public ACL ──────────────────────────────────────────────────
    for match in _PUBLIC_ACL.finditer(content):
        line = content[: match.start()].count("\n") + 1
        resource = _nearest_resource(content, match.start())
        _emit(
            ScanFinding(
                rule_id="TF013",
                severity=Severity.CRITICAL,
                category=Category.STORAGE,
                title="S3 bucket has public ACL",
                message="S3 bucket ACL is set to public-read or public-read-write. This exposes all objects.",
                file=rel_path,
                line=line,
                resource=resource,
                suggestion='Remove the acl attribute or set acl = "private"',
                controls=["public_exposure", "data_protection"],
            )
        )

    # ── TF002: S3 bucket missing public access block (cross-file aware) ───────
    local_has_pab = bool(re.search(r'resource\s+"aws_s3_bucket_public_access_block"', content))
    protected = protected_s3_buckets or set()
    for m in re.finditer(r'resource\s+"aws_s3_bucket"\s+"([^"]+)"', content):
        bname = m.group(1)
        if bname in protected or local_has_pab or (repo_has_any_pab and not protected):
            continue
        start = content[: m.start()].count("\n") + 1
        _emit(
            ScanFinding(
                rule_id="TF002",
                severity=Severity.HIGH,
                category=Category.STORAGE,
                title="S3 bucket missing public access block",
                message=(
                    f"aws_s3_bucket.{bname} has no aws_s3_bucket_public_access_block. "
                    "Objects may be publicly accessible."
                ),
                file=rel_path,
                line=start,
                resource=f"aws_s3_bucket.{bname}",
                suggestion="Add aws_s3_bucket_public_access_block with block_public_acls = block_public_policy = true",
                controls=["public_exposure", "data_protection"],
            )
        )

    # ── TF009: Missing provider version constraints ───────────────────────────
    if (
        re.search(r'\bprovider\s+"', content)
        and not re.search(r"\brequired_providers\s*\{", content)
        and not repo_has_required_providers
    ):
        _emit(
            ScanFinding(
                rule_id="TF009",
                severity=Severity.LOW,
                category=Category.BEST_PRACTICE,
                title="Missing provider version constraints",
                message="No required_providers block found. Provider versions are unpinned and may break on updates.",
                file=rel_path,
                line=1,
                suggestion=(
                    'Add terraform { required_providers { aws = { source = "hashicorp/aws", version = "~> 5.0" } } }'
                ),
                controls=["change_management"],
            )
        )

    # ── TF021: Module unpinned / mutable Git source ───────────────────────────
    if ast and isinstance(ast.get("module"), list):
        for mod_entry in ast["module"]:
            if not isinstance(mod_entry, dict):
                continue
            for raw_mname, mattrs in mod_entry.items():
                mname = str(raw_mname).strip('"')
                if not isinstance(mattrs, dict):
                    continue
                src = str(mattrs.get("source", "")).strip('"')
                if _is_mutable_module_git_source(src):
                    mline = _find_module_line(content, mname)
                    _emit(
                        ScanFinding(
                            rule_id="TF021",
                            severity=Severity.MEDIUM,
                            category=Category.BEST_PRACTICE,
                            title="Terraform module uses unpinned or mutable Git ref",
                            message=f"module.{mname} uses mutable source '{src}' without an immutable tag or SHA.",
                            file=rel_path,
                            line=mline,
                            resource=f"module.{mname}",
                            suggestion="Pin module Git source using ?ref=vX.Y.Z or full commit SHA",
                            controls=["change_management", "vulnerability_management"],
                        )
                    )

    # ── Per-resource AST + Fallback evaluation (AWS, GCP, Azure) ──────────────
    for res_type, res_name, attrs, body, start_line in parsed_resources:
        addr = f"{res_type}.{res_name}"

        # TF003: force_destroy on storage
        if res_type in ("aws_s3_bucket", "google_storage_bucket", "aws_dynamodb_table"):
            if _bool_attr(attrs, body, "force_destroy") is True:
                _emit(
                    ScanFinding(
                        rule_id="TF003",
                        severity=Severity.HIGH,
                        category=Category.STORAGE,
                        title=f"force_destroy enabled on {res_type}",
                        message=f"{addr} has force_destroy=true. This allows destroying non-empty storage.",
                        file=rel_path,
                        line=start_line,
                        resource=addr,
                        suggestion="Set force_destroy = false or protect with lifecycle prevent_destroy",
                        controls=["data_protection", "backup_retention"],
                    )
                )

        # TF004: RDS skip_final_snapshot
        if res_type in ("aws_db_instance", "aws_rds_cluster", "aws_rds_cluster_instance"):
            if _bool_attr(attrs, body, "skip_final_snapshot") is True:
                _emit(
                    ScanFinding(
                        rule_id="TF004",
                        severity=Severity.HIGH,
                        category=Category.STORAGE,
                        title="RDS skip_final_snapshot enabled",
                        message=f"{addr}: No final snapshot will be taken before deletion.",
                        file=rel_path,
                        line=start_line,
                        resource=addr,
                        suggestion="Set skip_final_snapshot = false and set final_snapshot_identifier",
                        controls=["backup_retention", "data_protection"],
                    )
                )

        # TF005: RDS missing deletion_protection
        if res_type in ("aws_db_instance", "aws_rds_cluster"):
            if _bool_attr(attrs, body, "deletion_protection") is not True:
                _emit(
                    ScanFinding(
                        rule_id="TF005",
                        severity=Severity.MEDIUM,
                        category=Category.STORAGE,
                        title="RDS missing deletion protection",
                        message=f"{addr} does not have deletion_protection = true.",
                        file=rel_path,
                        line=start_line,
                        resource=addr,
                        suggestion="Add deletion_protection = true",
                        controls=["data_protection", "backup_retention"],
                    )
                )

        # TF014: RDS publicly accessible
        if res_type in ("aws_db_instance", "aws_rds_instance", "aws_rds_cluster_instance"):
            if _bool_attr(attrs, body, "publicly_accessible") is True:
                _emit(
                    ScanFinding(
                        rule_id="TF014",
                        severity=Severity.CRITICAL,
                        category=Category.NETWORK,
                        title="RDS instance is publicly accessible",
                        message=f"{addr} is exposed to the internet.",
                        file=rel_path,
                        line=start_line,
                        resource=addr,
                        suggestion="Set publicly_accessible = false and use private subnets",
                        controls=["public_exposure", "network_exposure"],
                    )
                )

        # TF010: EBS unencrypted
        if res_type in ("aws_ebs_volume", "aws_instance"):
            enc = _bool_attr(attrs, body, "encrypted")
            has_kms = bool((attrs and "kms_key_id" in attrs) or "kms_key_id" in body)
            if enc is not True and not has_kms:
                _emit(
                    ScanFinding(
                        rule_id="TF010",
                        severity=Severity.MEDIUM,
                        category=Category.ENCRYPTION,
                        title="EBS volume not encrypted at rest",
                        message=f"{addr}: No encryption configured.",
                        file=rel_path,
                        line=start_line,
                        resource=addr,
                        suggestion="Add encrypted = true and kms_key_id for compliance",
                        controls=["encryption_at_rest"],
                    )
                )

        # TF008: KMS key deletion window too short
        if res_type == "aws_kms_key":
            val = _int_attr(attrs, body, "deletion_window_in_days")
            if val is not None and val < 7:
                _emit(
                    ScanFinding(
                        rule_id="TF008",
                        severity=Severity.MEDIUM,
                        category=Category.ENCRYPTION,
                        title="KMS key deletion window is too short",
                        message=f"{addr}: deletion_window_in_days={val}. Minimum recommended is 7.",
                        file=rel_path,
                        line=start_line,
                        resource=addr,
                        suggestion="Set deletion_window_in_days to at least 7 (max 30) to allow recovery",
                        controls=["data_protection", "encryption_at_rest"],
                    )
                )

        # TF011: Lambda missing reserved_concurrent_executions
        if res_type == "aws_lambda_function":
            has_rce = (attrs is not None and "reserved_concurrent_executions" in attrs) or (
                _attr_value(body, "reserved_concurrent_executions") is not None
            )
            if not has_rce:
                _emit(
                    ScanFinding(
                        rule_id="TF011",
                        severity=Severity.LOW,
                        category=Category.COMPUTE,
                        title="Lambda missing reserved_concurrent_executions",
                        message=(
                            f"{addr}: No concurrency limit set. "
                            "An event storm can exhaust the regional Lambda concurrency pool."
                        ),
                        file=rel_path,
                        line=start_line,
                        resource=addr,
                        suggestion="Set reserved_concurrent_executions to an appropriate limit (or 0 to disable)",
                        controls=["resource_management"],
                    )
                )

        # TF015: Secrets Manager secret missing rotation
        if res_type == "aws_secretsmanager_secret":
            has_rotation = (
                "rotation_lambda_arn" in body
                or (attrs is not None and "rotation_lambda_arn" in attrs)
                or re.search(r'resource\s+"aws_secretsmanager_secret_rotation"', content)
            )
            if not has_rotation:
                _emit(
                    ScanFinding(
                        rule_id="TF015",
                        severity=Severity.MEDIUM,
                        category=Category.SECRETS,
                        title="Secrets Manager secret missing rotation",
                        message=f"{addr}: No rotation configured. Long-lived secrets increase breach impact.",
                        file=rel_path,
                        line=start_line,
                        resource=addr,
                        suggestion="Add aws_secretsmanager_secret_rotation or set rotation_lambda_arn",
                        controls=["secrets_management", "access_control"],
                    )
                )

        # TF016 (GCP): GCS IAM public principal (allUsers / allAuthenticatedUsers)
        if res_type in ("google_storage_bucket_iam_member", "google_storage_bucket_iam_binding"):
            if re.search(r"\b(?:allUsers|allAuthenticatedUsers)\b", body):
                _emit(
                    ScanFinding(
                        rule_id="TF016",
                        severity=Severity.CRITICAL,
                        category=Category.IAM,
                        title="GCS bucket IAM grants public access",
                        message=f"{addr} grants storage access to allUsers or allAuthenticatedUsers.",
                        file=rel_path,
                        line=start_line,
                        resource=addr,
                        suggestion="Replace public principal with an explicit Google serviceAccount or group",
                        controls=["public_exposure", "access_control"],
                    )
                )

        # TF017 (GCP): Compute firewall open to 0.0.0.0/0
        if res_type == "google_compute_firewall":
            direction = (_str_attr(attrs, body, "direction") or "INGRESS").upper()
            if direction == "INGRESS" and "0.0.0.0/0" in body and "allow" in body:
                _emit(
                    ScanFinding(
                        rule_id="TF017",
                        severity=Severity.HIGH,
                        category=Category.NETWORK,
                        title="GCP firewall rule allows ingress from 0.0.0.0/0",
                        message=f"{addr} permits inbound traffic from any IPv4 source (0.0.0.0/0).",
                        file=rel_path,
                        line=start_line,
                        resource=addr,
                        suggestion="Restrict source_ranges to IAP (35.235.240.0/20) or internal VPC CIDRs",
                        controls=["public_exposure"],
                    )
                )

        # TF018 (GCP): Cloud SQL public IPv4 without SSL enforcement
        if res_type == "google_sql_database_instance":
            ipv4_public = bool(re.search(r"ipv4_enabled\s*=\s*true", body, re.IGNORECASE))
            ssl_enforced = bool(
                re.search(r"require_ssl\s*=\s*true|ssl_mode\s*=\s*\"ENCRYPTED_ONLY\"", body, re.IGNORECASE)
            )
            if ipv4_public and not ssl_enforced:
                _emit(
                    ScanFinding(
                        rule_id="TF018",
                        severity=Severity.HIGH,
                        category=Category.ENCRYPTION,
                        title="Cloud SQL instance exposed on public IPv4 without SSL enforcement",
                        message=f"{addr} enables public IPv4 without require_ssl = true.",
                        file=rel_path,
                        line=start_line,
                        resource=addr,
                        suggestion="Set ipv4_enabled = false or enforce require_ssl = true in ip_configuration",
                        controls=["public_exposure", "encryption_in_transit"],
                    )
                )

        # TF019 (Azure): Storage account public blob access
        if res_type == "azurerm_storage_account":
            if _bool_attr(attrs, body, "allow_nested_items_to_be_public") is True:
                _emit(
                    ScanFinding(
                        rule_id="TF019",
                        severity=Severity.HIGH,
                        category=Category.STORAGE,
                        title="Azure Storage Account allows public blob access",
                        message=f"{addr} sets allow_nested_items_to_be_public = true.",
                        file=rel_path,
                        line=start_line,
                        resource=addr,
                        suggestion="Set allow_nested_items_to_be_public = false",
                        controls=["public_exposure"],
                    )
                )

        # TF020 (Azure): NSG rule unrestricted inbound access
        if res_type == "azurerm_network_security_rule":
            direction = (_str_attr(attrs, body, "direction") or "").lower()
            access = (_str_attr(attrs, body, "access") or "").lower()
            src_pref = _str_attr(attrs, body, "source_address_prefix") or ""
            if direction == "inbound" and access == "allow" and src_pref in ("*", "0.0.0.0/0", "Internet"):
                _emit(
                    ScanFinding(
                        rule_id="TF020",
                        severity=Severity.HIGH,
                        category=Category.NETWORK,
                        title="Azure NSG rule allows unrestricted inbound access",
                        message=f"{addr} allows inbound traffic from '{src_pref}'.",
                        file=rel_path,
                        line=start_line,
                        resource=addr,
                        suggestion="Restrict source_address_prefix to internal VNet CIDR blocks",
                        controls=["public_exposure"],
                    )
                )

    return findings


def _contains_star(val: Any) -> bool:
    if val == "*":
        return True
    if isinstance(val, list):
        return any(str(x).strip('"') == "*" for x in val)
    return False


def _is_resourceless_readonly_actions(val: Any) -> bool:
    """Return True iff `val` is a non-empty list of AWS resource-less read-only inspection APIs."""
    items = [val] if isinstance(val, str) else val if isinstance(val, list) else []
    cleaned = [str(x).strip().strip('"').strip("'") for x in items if str(x).strip()]
    if not cleaned:
        return False
    return all(bool(_RESOURCELESS_READONLY_IAM_RE.match(act)) for act in cleaned)


def _find_data_line(content: str, dtype: str, dname: str) -> int:
    m = re.search(rf'data\s+"{re.escape(dtype)}"\s+"{re.escape(dname)}"\s*\{{', content)
    return content[: m.start()].count("\n") + 1 if m else 1


def _is_mutable_module_git_source(src: str) -> bool:
    if not src:
        return False
    if not (src.startswith("git::") or src.startswith("github.com/") or src.startswith("git@")):
        return False
    if "?ref=" not in src:
        return True
    return bool(_MUTABLE_GIT_REF.search(src))


def _find_module_line(content: str, mod_name: str) -> int:
    m = re.search(rf'module\s+"{re.escape(mod_name)}"\s*\{{', content)
    return content[: m.start()].count("\n") + 1 if m else 1


def _str_attr(attrs: dict[str, Any] | None, body: str, name: str) -> str | None:
    if isinstance(attrs, dict) and name in attrs:
        val = attrs[name]
        if isinstance(val, list) and val:
            val = val[0]
        return str(val).strip().strip('"').strip("'")
    return _attr_value(body, name)


def _bool_attr(attrs: dict[str, Any] | None, body: str, name: str) -> bool | None:
    if isinstance(attrs, dict) and name in attrs:
        v = attrs[name]
        if isinstance(v, bool):
            return v
        if isinstance(v, str) and v.lower() in ("true", "false"):
            return v.lower() == "true"
    raw = _attr_value(body, name)
    if raw is None:
        return None
    if raw.lower() in ("true", "1"):
        return True
    if raw.lower() in ("false", "0"):
        return False
    return None


def _int_attr(attrs: dict[str, Any] | None, body: str, name: str) -> int | None:
    if isinstance(attrs, dict) and name in attrs:
        try:
            return int(attrs[name])
        except (TypeError, ValueError):
            pass
    raw = _attr_value(body, name)
    if raw is not None:
        try:
            return int(raw)
        except ValueError:
            return None
    return None


def _nearest_resource(content: str, pos: int) -> str | None:
    before = content[:pos]
    res_matches = list(_RE_RESOURCE.finditer(before))
    data_matches = list(_RE_DATA.finditer(before))
    best_pos = -1
    best_addr: str | None = None
    if res_matches and res_matches[-1].start() > best_pos:
        m = res_matches[-1]
        best_pos = m.start()
        best_addr = f"{m.group(1)}.{m.group(2)}"
    if data_matches and data_matches[-1].start() > best_pos:
        m = data_matches[-1]
        best_addr = f"data.{m.group(1)}.{m.group(2)}"
    return best_addr


def _extract_resource_blocks(content: str) -> list[tuple[str, str, str, int]]:
    results: list[tuple[str, str, str, int]] = []
    pattern = re.compile(r'resource\s+"([^"]+)"\s+"([^"]+)"\s*\{', re.MULTILINE)
    for match in pattern.finditer(content):
        start = match.end()
        res_type = match.group(1)
        res_name = match.group(2)
        start_line = content[: match.start()].count("\n") + 1
        depth = 1
        i = start
        in_quote = False
        while i < len(content) and depth > 0:
            char = content[i]
            if char == '"' and (i == 0 or content[i - 1] != "\\"):
                in_quote = not in_quote
            elif not in_quote:
                if char == "{":
                    depth += 1
                elif char == "}":
                    depth -= 1
            i += 1
        body = content[start : max(start, i - 1)]
        results.append((res_type, res_name, body, start_line))
    return results


def _attr_value(body: str, attr: str) -> str | None:
    pattern = re.compile(rf"^\s*{re.escape(attr)}\s*=\s*(.+)$", re.MULTILINE)
    m = pattern.search(body)
    if m:
        raw = m.group(1).split("#")[0].strip()
        return raw.strip('"').strip("'")
    return None


def _try_hcl2(content: str) -> dict[str, Any] | None:
    try:
        import hcl2

        parsed = hcl2.loads(content)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None

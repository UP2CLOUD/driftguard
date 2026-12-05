"""Canonical registry of all 40 DriftGuard static & AST security rules."""

from __future__ import annotations

from typing import Any

from ..compliance_catalog import compliance_refs_for_controls

DOCS_BASE = "https://driftguard.io/docs/rules"


def rule_docs_url(rule_id: str) -> str:
    return f"{DOCS_BASE}#{rule_id}"


_RAW_RULES: tuple[dict[str, Any], ...] = (
    # ── Terraform / OpenTofu (AWS, GCP, Azure, Supply-Chain) ──────────────────
    {
        "id": "TF001",
        "category": "terraform",
        "cloud": "aws",
        "severity": "critical",
        "title": "IAM policy allows all resources (*)",
        "controls": ["access_control"],
        "remediation": 'Scope Resource to explicit ARNs (e.g. "arn:aws:s3:::my-bucket/*").',
        "secure_example": (
            'Statement = [{ Effect = "Allow", Action = ["s3:GetObject"], Resource = ["arn:aws:s3:::corp-logs/*"] }]'
        ),
    },
    {
        "id": "TF002",
        "category": "terraform",
        "cloud": "aws",
        "severity": "high",
        "title": "S3 bucket missing public access block",
        "controls": ["public_exposure", "encryption_at_rest"],
        "remediation": "Attach an aws_s3_bucket_public_access_block with all four block/ignore flags set to true.",
        "secure_example": (
            'resource "aws_s3_bucket_public_access_block" "data" {\n'
            "  bucket                  = aws_s3_bucket.data.id\n"
            "  block_public_acls       = true\n"
            "  block_public_policy     = true\n"
            "  ignore_public_acls      = true\n"
            "  restrict_public_buckets = true\n}"
        ),
    },
    {
        "id": "TF003",
        "category": "terraform",
        "cloud": "multi",
        "severity": "high",
        "title": "force_destroy enabled on storage resource",
        "controls": ["backup_retention", "encryption_at_rest"],
        "remediation": "Set force_destroy = false and add lifecycle { prevent_destroy = true } on production stores.",
        "secure_example": "force_destroy = false",
    },
    {
        "id": "TF004",
        "category": "terraform",
        "cloud": "aws",
        "severity": "high",
        "title": "RDS skip_final_snapshot enabled",
        "controls": ["backup_retention"],
        "remediation": "Set skip_final_snapshot = false and configure final_snapshot_identifier.",
        "secure_example": 'skip_final_snapshot       = false\nfinal_snapshot_identifier = "prod-db-final"',
    },
    {
        "id": "TF005",
        "category": "terraform",
        "cloud": "aws",
        "severity": "medium",
        "title": "RDS missing deletion protection",
        "controls": ["backup_retention", "change_management"],
        "remediation": "Enable deletion_protection = true on production database instances and clusters.",
        "secure_example": "deletion_protection = true",
    },
    {
        "id": "TF006",
        "category": "terraform",
        "cloud": "multi",
        "severity": "high",
        "title": "Potential hardcoded secret",
        "controls": ["access_control", "encryption_at_rest"],
        "remediation": (
            "Reference a secret manager data source or a sensitive input variable instead of literal strings."
        ),
        "secure_example": "password = var.db_password # variable marked sensitive = true",
    },
    {
        "id": "TF007",
        "category": "terraform",
        "cloud": "aws",
        "severity": "high",
        "title": "Security group open to world (0.0.0.0/0 or ::/0)",
        "controls": ["public_exposure"],
        "remediation": "Restrict ingress CIDR blocks to VPN, ALB security group, or internal VPC subnets.",
        "secure_example": 'cidr_blocks = ["10.0.0.0/16"]',
    },
    {
        "id": "TF008",
        "category": "terraform",
        "cloud": "aws",
        "severity": "medium",
        "title": "KMS key deletion window too short",
        "controls": ["encryption_at_rest", "backup_retention"],
        "remediation": "Set deletion_window_in_days between 7 and 30 days.",
        "secure_example": "deletion_window_in_days = 30",
    },
    {
        "id": "TF009",
        "category": "terraform",
        "cloud": "multi",
        "severity": "low",
        "title": "Missing provider version constraints",
        "controls": ["change_management"],
        "remediation": "Declare terraform { required_providers { ... } } with explicit version constraints.",
        "secure_example": (
            'terraform {\n  required_providers {\n    aws = { source = "hashicorp/aws", version = "~> 5.0" }\n  }\n}'
        ),
    },
    {
        "id": "TF010",
        "category": "terraform",
        "cloud": "aws",
        "severity": "medium",
        "title": "EBS volume not encrypted at rest",
        "controls": ["encryption_at_rest"],
        "remediation": "Set encrypted = true and optionally bind a customer-managed kms_key_id.",
        "secure_example": "encrypted = true",
    },
    {
        "id": "TF011",
        "category": "terraform",
        "cloud": "aws",
        "severity": "low",
        "title": "Lambda missing reserved_concurrent_executions",
        "controls": ["change_management"],
        "remediation": "Set reserved_concurrent_executions to bound blast radius under traffic spikes.",
        "secure_example": "reserved_concurrent_executions = 50",
    },
    {
        "id": "TF012",
        "category": "terraform",
        "cloud": "aws",
        "severity": "high",
        "title": "IAM policy allows all actions (*)",
        "controls": ["access_control"],
        "remediation": "Grant only the explicit service actions required by the workload.",
        "secure_example": 'Action = ["s3:GetObject", "s3:ListBucket"]',
    },
    {
        "id": "TF013",
        "category": "terraform",
        "cloud": "aws",
        "severity": "critical",
        "title": "S3 bucket has public ACL",
        "controls": ["public_exposure", "encryption_at_rest"],
        "remediation": 'Remove public ACLs and set acl = "private" with bucket owner enforced.',
        "secure_example": 'acl = "private"',
    },
    {
        "id": "TF014",
        "category": "terraform",
        "cloud": "aws",
        "severity": "critical",
        "title": "RDS instance publicly accessible",
        "controls": ["public_exposure"],
        "remediation": "Set publicly_accessible = false and place RDS in private subnets.",
        "secure_example": "publicly_accessible = false",
    },
    {
        "id": "TF015",
        "category": "terraform",
        "cloud": "aws",
        "severity": "medium",
        "title": "Secrets Manager secret missing rotation",
        "controls": ["access_control"],
        "remediation": "Configure aws_secretsmanager_secret_rotation for automatic credential rotation.",
        "secure_example": (
            'resource "aws_secretsmanager_secret_rotation" "db" {\n'
            "  secret_id           = aws_secretsmanager_secret.db.id\n"
            "  rotation_lambda_arn = aws_lambda_function.rotate.arn\n}"
        ),
    },
    {
        "id": "TF016",
        "category": "terraform",
        "cloud": "gcp",
        "severity": "critical",
        "title": "GCS bucket IAM grants public access (allUsers / allAuthenticatedUsers)",
        "controls": ["public_exposure", "access_control"],
        "remediation": "Bind IAM roles only to explicit service accounts or Google Workspace groups.",
        "secure_example": 'member = "serviceAccount:${google_service_account.app.email}"',
    },
    {
        "id": "TF017",
        "category": "terraform",
        "cloud": "gcp",
        "severity": "high",
        "title": "GCP firewall rule allows ingress from 0.0.0.0/0",
        "controls": ["public_exposure"],
        "remediation": (
            "Restrict source_ranges to internal subnets, Cloud IAP (35.235.240.0/20), or load balancer ranges."
        ),
        "secure_example": 'source_ranges = ["35.235.240.0/20"]',
    },
    {
        "id": "TF018",
        "category": "terraform",
        "cloud": "gcp",
        "severity": "high",
        "title": "Cloud SQL instance exposed on public IPv4 without SSL enforcement",
        "controls": ["public_exposure", "encryption_in_transit"],
        "remediation": "Disable ipv4_enabled or enforce require_ssl = true on ip_configuration.",
        "secure_example": "ip_configuration {\n  ipv4_enabled = false\n  require_ssl  = true\n}",
    },
    {
        "id": "TF019",
        "category": "terraform",
        "cloud": "azure",
        "severity": "high",
        "title": "Azure Storage Account allows public blob access",
        "controls": ["public_exposure"],
        "remediation": "Set allow_nested_items_to_be_public = false on azurerm_storage_account.",
        "secure_example": "allow_nested_items_to_be_public = false",
    },
    {
        "id": "TF020",
        "category": "terraform",
        "cloud": "azure",
        "severity": "high",
        "title": "Azure NSG rule allows unrestricted inbound access",
        "controls": ["public_exposure"],
        "remediation": "Scope source_address_prefix to internal VNet CIDRs instead of '*' or 'Internet'.",
        "secure_example": 'source_address_prefix = "10.1.0.0/16"',
    },
    {
        "id": "TF021",
        "category": "terraform",
        "cloud": "multi",
        "severity": "medium",
        "title": "Terraform module uses unpinned or mutable Git ref",
        "controls": ["change_management", "vulnerability_management"],
        "remediation": "Pin Git module sources to an immutable tag or commit SHA (?ref=v1.4.2 or ?ref=<sha>).",
        "secure_example": 'source = "git::https://github.com/org/mod.git?ref=v1.4.2"',
    },
    # ── Kubernetes ────────────────────────────────────────────────────────────
    {
        "id": "K8S001",
        "category": "kubernetes",
        "cloud": "k8s",
        "severity": "critical",
        "title": "Privileged container",
        "controls": ["container_security", "access_control"],
        "remediation": "Set securityContext.privileged: false.",
        "secure_example": "securityContext:\n  privileged: false",
    },
    {
        "id": "K8S002",
        "category": "kubernetes",
        "cloud": "k8s",
        "severity": "medium",
        "title": "Missing resource limits",
        "controls": ["container_security", "change_management"],
        "remediation": "Specify resources.limits.cpu and resources.limits.memory.",
        "secure_example": 'resources:\n  limits:\n    cpu: "500m"\n    memory: "512Mi"',
    },
    {
        "id": "K8S003",
        "category": "kubernetes",
        "cloud": "k8s",
        "severity": "critical",
        "title": "hostPID / hostNetwork enabled",
        "controls": ["container_security", "public_exposure"],
        "remediation": "Remove hostPID: true and hostNetwork: true from pod spec.",
        "secure_example": "hostPID: false\nhostNetwork: false",
    },
    {
        "id": "K8S004",
        "category": "kubernetes",
        "cloud": "k8s",
        "severity": "medium",
        "title": "Container may run as root",
        "controls": ["container_security"],
        "remediation": "Set runAsNonRoot: true and an explicit non-zero runAsUser.",
        "secure_example": "securityContext:\n  runAsNonRoot: true\n  runAsUser: 1000",
    },
    {
        "id": "K8S005",
        "category": "kubernetes",
        "cloud": "k8s",
        "severity": "high",
        "title": "allowPrivilegeEscalation not disabled",
        "controls": ["container_security", "access_control"],
        "remediation": "Set securityContext.allowPrivilegeEscalation: false.",
        "secure_example": "securityContext:\n  allowPrivilegeEscalation: false",
    },
    {
        "id": "K8S006",
        "category": "kubernetes",
        "cloud": "k8s",
        "severity": "medium",
        "title": "Image using :latest or untagged",
        "controls": ["vulnerability_management", "change_management"],
        "remediation": "Pin container images to an immutable version tag or @sha256 digest.",
        "secure_example": "image: ghcr.io/org/service:1.8.2",
    },
    {
        "id": "K8S007",
        "category": "kubernetes",
        "cloud": "k8s",
        "severity": "low",
        "title": "Missing readinessProbe",
        "controls": ["container_security"],
        "remediation": "Configure readinessProbe to prevent routing traffic to uninitialized pods.",
        "secure_example": "readinessProbe:\n  httpGet:\n    path: /ready\n    port: 8080",
    },
    {
        "id": "K8S008",
        "category": "kubernetes",
        "cloud": "k8s",
        "severity": "medium",
        "title": "Container missing securityContext",
        "controls": ["container_security", "access_control"],
        "remediation": "Add a container securityContext locking down root, privilege escalation, and rootfs.",
        "secure_example": (
            "securityContext:\n  runAsNonRoot: true\n  allowPrivilegeEscalation: false\n  readOnlyRootFilesystem: true"
        ),
    },
    {
        "id": "K8S009",
        "category": "kubernetes",
        "cloud": "k8s",
        "severity": "low",
        "title": "Root filesystem is writable",
        "controls": ["container_security"],
        "remediation": "Set readOnlyRootFilesystem: true and mount emptyDir for ephemeral scratch paths.",
        "secure_example": "securityContext:\n  readOnlyRootFilesystem: true",
    },
    {
        "id": "K8S010",
        "category": "kubernetes",
        "cloud": "k8s",
        "severity": "critical",
        "title": "Container granted ALL capabilities",
        "controls": ["container_security", "access_control"],
        "remediation": "Drop ALL capabilities and add only minimal Linux capabilities if strictly needed.",
        "secure_example": 'securityContext:\n  capabilities:\n    drop: ["ALL"]',
    },
    # ── GitHub Actions ────────────────────────────────────────────────────────
    {
        "id": "GHA001",
        "category": "github_actions",
        "cloud": "github",
        "severity": "high",
        "title": "Unpinned action (uses mutable ref instead of full SHA)",
        "controls": ["change_management", "vulnerability_management"],
        "remediation": "Pin third-party actions to a full 40-character commit SHA.",
        "secure_example": "uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683 # v4",
    },
    {
        "id": "GHA002",
        "category": "github_actions",
        "cloud": "github",
        "severity": "critical",
        "title": "ACTIONS_ALLOW_UNSECURE_COMMANDS enabled",
        "controls": ["change_management", "vulnerability_management"],
        "remediation": "Remove ACTIONS_ALLOW_UNSECURE_COMMANDS and write to $GITHUB_OUTPUT / $GITHUB_ENV.",
        "secure_example": 'echo "result=ok" >> "$GITHUB_OUTPUT"',
    },
    {
        "id": "GHA003",
        "category": "github_actions",
        "cloud": "github",
        "severity": "critical",
        "title": "Script injection via github.event interpolation",
        "controls": ["vulnerability_management"],
        "remediation": 'Bind untrusted github.event.* fields to an env: variable and quote "$VAR" in shell.',
        "secure_example": 'env:\n  PR_TITLE: ${{ github.event.pull_request.title }}\nrun: echo "$PR_TITLE"',
    },
    {
        "id": "GHA004",
        "category": "github_actions",
        "cloud": "github",
        "severity": "medium",
        "title": "Workflow missing explicit permissions",
        "controls": ["access_control"],
        "remediation": "Declare least-privilege workflow permissions (e.g. contents: read).",
        "secure_example": "permissions:\n  contents: read",
    },
    {
        "id": "GHA005",
        "category": "github_actions",
        "cloud": "github",
        "severity": "critical",
        "title": "pull_request_target with unsafe PR head checkout",
        "controls": ["access_control", "vulnerability_management"],
        "remediation": (
            "Trigger on pull_request instead, or never check out untrusted PR head code under pull_request_target."
        ),
        "secure_example": "on:\n  pull_request:\n    branches: [main]",
    },
    {
        "id": "GHA006",
        "category": "github_actions",
        "cloud": "github",
        "severity": "high",
        "title": "Secret directly interpolated in run step",
        "controls": ["access_control"],
        "remediation": "Pass secrets via step env: variables rather than inline ${{ secrets.* }} shell interpolation.",
        "secure_example": "env:\n  API_TOKEN: ${{ secrets.API_TOKEN }}\nrun: ./deploy.sh",
    },
    {
        "id": "GHA007",
        "category": "github_actions",
        "cloud": "github",
        "severity": "high",
        "title": "Remote script execution via curl | bash",
        "controls": ["vulnerability_management", "change_management"],
        "remediation": "Download release artifacts, verify SHA-256 checksums, and then execute.",
        "secure_example": "curl -fsSLO https://example.com/tool.tar.gz && sha256sum -c tool.sha256",
    },
    {
        "id": "GHA008",
        "category": "github_actions",
        "cloud": "github",
        "severity": "medium",
        "title": "Untrusted event data in if: condition",
        "controls": ["vulnerability_management", "access_control"],
        "remediation": "Avoid evaluating attacker-controlled issue/PR body or title directly in workflow conditionals.",
        "secure_example": "if: github.event_name == 'pull_request'",
    },
    # ── AI Runtime & Prompt-Injection Defense ─────────────────────────────────
    {
        "id": "IAC-PI-001",
        "category": "prompt_injection",
        "cloud": "ai_runtime",
        "severity": "critical",
        "title": "Adversarial prompt-injection instruction embedded in IaC",
        "controls": ["change_management", "vulnerability_management"],
        "remediation": (
            "Remove instruction-override comments/strings attempting to manipulate AI code reviewers or agents."
        ),
        "secure_example": "# Standard operational comment describing infrastructure ownership",
    },
)


def get_all_rules() -> list[dict[str, Any]]:
    """Return full enriched list of all 40 DriftGuard rules."""
    out: list[dict[str, Any]] = []
    for r in _RAW_RULES:
        rid = r["id"]
        controls = list(r["controls"])
        out.append(
            {
                "id": rid,
                "category": r["category"],
                "cloud": r["cloud"],
                "severity": r["severity"],
                "title": r["title"],
                "controls": controls,
                "compliance": compliance_refs_for_controls(controls),
                "remediation": r["remediation"],
                "secure_example": r["secure_example"],
                "docs_url": rule_docs_url(rid),
            }
        )
    return out


def get_rule_by_id(rule_id: str) -> dict[str, Any] | None:
    target = rule_id.strip().upper()
    for r in get_all_rules():
        if r["id"].upper() == target:
            return r
    return None

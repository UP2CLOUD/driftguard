"""
Manual scan API — trigger a static IaC scan without GitHub webhook.

This endpoint allows:
  1. Uploading a tar.gz of IaC files and scanning them in-process
  2. Triggering a scan of a known repository by installation_id + repo name
  3. Re-running a previous scan

No terraform binary, checkov, or AWS credentials required for static scan.
"""

from __future__ import annotations

import hashlib
import hmac
import io
import tarfile
import tempfile
import time
from datetime import UTC
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from driftguard.api.deps import require_internal_auth
from driftguard.core.db import get_db
from driftguard.core.logging import log
from driftguard.core.rate_limit import rate_limit
from driftguard.db.models import Analysis, AuditLog, Organization, PullRequest, Repository, RuntimeEvent
from driftguard.db.models import Finding as FindingModel
from driftguard.services.analysis.ai_review import run_ai_review
from driftguard.services.quota import try_consume_manual_scan_quota
from driftguard.services.scanner.engine import ScanResult, scan_directory

router = APIRouter(prefix="/scans", tags=["scans"])
playground_router = APIRouter(prefix="/playground", tags=["playground"])

QUOTA_EXCEEDED_DETAIL = "Monthly scan limit reached. Upgrade your plan or wait for the next billing cycle."


async def _enforce_scan_quota(db: AsyncSession, org: Organization) -> None:
    """Consume one unit of monthly scan quota; raise 402 when exhausted.

    Fails open on infrastructure errors, matching the webhook analysis path.
    """
    try:
        allowed = await try_consume_manual_scan_quota(db, org)
    except Exception as exc:  # noqa: BLE001
        log.warning("scan.quota_gate_failed", extra={"org_id": org.id, "error": str(exc)})
        return
    if not allowed:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, QUOTA_EXCEEDED_DETAIL)


class ScanFindingOut(BaseModel):
    rule_id: str
    severity: str
    category: str
    title: str
    message: str
    file: str
    line: int | None
    resource: str | None
    suggestion: str | None
    controls: list[str]
    compliance: list[str] = Field(default_factory=list)
    autofix_patch: str | None = None
    autofix_replacement: str | None = None
    docs_url: str | None = None


class ScanResultOut(BaseModel):
    scan_id: str
    status: Literal["completed", "failed", "empty"]
    risk_score: int
    files_scanned: int
    tf_files: int
    k8s_files: int
    gha_files: int
    critical: int
    high: int
    medium: int
    low: int
    findings: list[ScanFindingOut]
    errors: list[str]
    duration_ms: int
    blast_radius: dict = Field(default_factory=dict)
    gate: str | None = None
    # Optional — set when linked to a DB analysis
    analysis_id: str | None = None
    ai_summary: str | None = None
    # Context fields populated when retrieving a stored analysis
    repo_full_name: str | None = None
    pr_number: int | None = None
    head_sha: str | None = None
    created_at: str | None = None


class PlaygroundScanRequest(BaseModel):
    files: dict[str, str] = Field(default_factory=dict, description="Map of relative filename -> file content")
    policy_yaml: str | None = Field(default=None, description="Optional .driftguard.yml content")
    plan_json: dict | None = Field(default=None, description="Optional terraform show -json object")


class TriggerScanRequest(BaseModel):
    installation_id: int
    repo_full_name: str
    # None = scan the repository's default branch (installation webhooks don't
    # carry default_branch, so a hardcoded "main" 404s on master-default repos)
    ref: str | None = None


@router.post(
    "/upload",
    response_model=ScanResultOut,
    status_code=200,
    summary="Scan uploaded IaC files",
    description="Upload a tar.gz archive of Terraform/Kubernetes/GHA files and get findings immediately.",
)
async def scan_upload(
    file: UploadFile = File(..., description="tar.gz archive of IaC files"),
    installation_id: int = Form(...),
    db: AsyncSession = Depends(get_db),
    _rl: None = Depends(rate_limit(per_minute=5, per_hour=20)),
) -> ScanResultOut:
    """
    POST /api/v1/scans/upload
    Content-Type: multipart/form-data

    Accepts a .tar.gz archive, extracts to a temp dir, runs static scanner.
    Results persisted to DB as Analysis + Findings.
    """
    if not file.filename or not file.filename.endswith((".tar.gz", ".tgz")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File must be a .tar.gz archive",
        )

    # Resolve org
    org = (
        (
            await db.execute(
                select(Organization)
                .where(Organization.github_installation_id == installation_id)
                .order_by(Organization.created_at.desc())
            )
        )
        .scalars()
        .first()
    )

    if not org:
        raise HTTPException(404, f"Installation {installation_id} not found")

    await _enforce_scan_quota(db, org)

    content = await file.read()
    if len(content) > 50 * 1024 * 1024:  # 50MB limit
        raise HTTPException(413, "Archive too large (max 50MB)")

    started = time.monotonic()

    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        try:
            with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as tf:
                members = tf.getmembers()
                if len(members) > 2000:
                    raise ValueError("Archive exceeds maximum entry count (2000)")
                safe_members: list[tarfile.TarInfo] = []
                total_uncompressed = 0
                for m in members:
                    if m.name.startswith("/") or ".." in Path(m.name).parts:
                        continue
                    if m.issym() or m.islnk() or m.isdev() or m.isfifo():
                        raise ValueError(f"Unsafe archive entry type: {m.name}")
                    if m.size > 10 * 1024 * 1024:
                        raise ValueError(f"Entry exceeds 10MB limit: {m.name}")
                    total_uncompressed += max(m.size, 0)
                    if total_uncompressed > 100 * 1024 * 1024:
                        raise ValueError("Uncompressed archive exceeds 100MB limit")
                    safe_members.append(m)
                tf.extractall(root, members=safe_members, filter="data")  # noqa: S202
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(400, f"Could not extract archive: {exc}") from exc

        result: ScanResult = await scan_directory(root)

    # Phase 5: AI review layer (grounded on scanner output, optional)
    try:
        ai_review = await run_ai_review(result, context={"repo": file.filename, "ref": "upload"})
    except Exception:

        class _FallbackReview:
            narrative = "_AI review unavailable._"

        ai_review = _FallbackReview()

    duration_ms = int((time.monotonic() - started) * 1000)

    # Apply org policy rules before persisting
    upload_policy_verdict = "pass"
    try:
        from driftguard.services.policy_engine import apply_policies

        _, upload_policy_verdict = await apply_policies(db, installation_id, result.findings)  # type: ignore[arg-type]
    except Exception as exc:
        log.warning("scan.upload.policy_failed", extra={"error": str(exc)})

    # Persist to DB (with AI summary and policy verdict)
    analysis_id = await _persist_scan(
        db=db,
        org_id=org.id,
        result=result,
        source="manual_upload",
        ref=file.filename,
        ai_summary=ai_review.narrative,
        policy_verdict=upload_policy_verdict,
    )

    resp = _to_response(result, duration_ms, analysis_id)
    resp.ai_summary = ai_review.narrative
    return resp


def _scoped_task_id(task_id: str, installation_id: int) -> str:
    from driftguard.core.config import settings

    payload = f"{installation_id}:{task_id}"
    signature = hmac.new(settings.secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}:{signature}"


@router.get(
    "/tasks/{task_id}",
    summary="Poll Celery task status for a queued scan",
)
async def get_task_status(
    task_id: str,
    installation_id: int | None = Query(None),
    _auth: str = Depends(require_internal_auth),
) -> dict:
    """Return current state of a queued scan task.

    Possible states: pending | started | completed | failed | unknown
    When state == completed, analysis_id is included.
    """
    if isinstance(installation_id, int):
        parts = task_id.split(":")
        if (
            len(parts) != 3
            or parts[0] != str(installation_id)
            or not hmac.compare_digest(task_id.encode(), _scoped_task_id(parts[1], installation_id).encode())
        ):
            raise HTTPException(404, "Task not found")
        task_id = parts[1]

    try:
        from driftguard.worker.app import celery_app

        result = celery_app.AsyncResult(task_id)
        state = result.state  # PENDING, STARTED, SUCCESS, FAILURE, RETRY, REVOKED
    except Exception:
        return {"state": "unknown", "error": "Scan status temporarily unavailable"}

    if state == "SUCCESS":
        task_result = result.result
        if isinstance(task_result, dict) and task_result.get("status") != "error" and task_result.get("analysis_id"):
            return {
                "state": "completed",
                "analysis_id": task_result["analysis_id"],
                "risk_score": task_result.get("risk_score"),
                "findings": task_result.get("findings"),
            }
    if state in ("FAILURE", "REVOKED", "SUCCESS"):
        return {"state": "failed", "error": "Scan failed. Please retry or contact support."}
    if state == "STARTED":
        return {"state": "started"}
    return {"state": "pending"}


@router.post(
    "/trigger",
    response_model=dict,
    status_code=202,
    summary="Trigger background scan of a GitHub repo",
)
async def trigger_scan(
    body: TriggerScanRequest,
    db: AsyncSession = Depends(get_db),
    _rl: None = Depends(rate_limit(per_minute=10, per_hour=50)),
) -> dict:
    """
    Enqueue a background scan of a GitHub repo.
    When celery_enabled=True: returns immediately with task_id.
    When celery_enabled=False: runs in-process and returns results.
    """
    from driftguard.core.config import settings

    org = (
        (await db.execute(select(Organization).where(Organization.github_installation_id == body.installation_id)))
        .scalars()
        .first()
    )
    if not org:
        raise HTTPException(404, "Installation not found")

    repo_row = (
        (
            await db.execute(
                select(Repository).where(Repository.org_id == org.id, Repository.full_name == body.repo_full_name)
            )
        )
        .scalars()
        .first()
    )
    if repo_row is not None and not repo_row.enabled:
        raise HTTPException(403, "Repository is disabled — enable it in the Repositories settings first")

    await _enforce_scan_quota(db, org)

    if settings.celery_enabled:
        # Persist the quota consumption before handing off — the Celery branch
        # never reaches a later commit in this request.
        await db.commit()
        try:
            from driftguard.worker.tasks import run_manual_scan

            task = run_manual_scan.delay(
                installation_id=body.installation_id,
                repo_full_name=body.repo_full_name,
                ref=body.ref,
            )
            return {
                "status": "queued",
                "task_id": _scoped_task_id(task.id, body.installation_id),
                "message": f"Scan queued for {body.repo_full_name}@{body.ref or 'default'}",
            }
        except Exception as exc:
            log.warning("scan.trigger.failed", extra={"error": str(exc)})
            raise HTTPException(500, "Failed to queue scan") from exc

    # In-process scan (no Celery/Redis required)
    try:
        result = await _run_scan_inprocess(
            db=db,
            org_id=org.id,
            installation_id=body.installation_id,
            repo_full_name=body.repo_full_name,
            ref=body.ref,
        )
        return result
    except HTTPException:
        raise
    except Exception as exc:
        log.warning("scan.trigger.inprocess.failed", extra={"error": str(exc)})
        raise HTTPException(500, f"Scan failed: {exc}") from exc


async def _run_scan_inprocess(
    *,
    db: AsyncSession,
    org_id: str,
    installation_id: int,
    repo_full_name: str,
    ref: str | None,
) -> dict:
    import io
    import tarfile
    import tempfile
    from pathlib import Path

    import httpx

    from driftguard.integrations.github import tarball_url
    from driftguard.services.scanner.engine import scan_directory

    url = tarball_url(repo_full_name, ref)
    try:
        from driftguard.integrations.github import installation_token

        token = await installation_token(installation_id)
    except Exception:
        # No GitHub App configured — fall back to unauthenticated (public repos)
        token = None

    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
        resp = await client.get(url, headers=headers)
        if resp.status_code == 404:
            raise HTTPException(
                404, f"Repository {repo_full_name}@{ref or 'default branch'} not found or not accessible"
            )
        resp.raise_for_status()
        archive = resp.content

    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tf:
            safe = [m for m in tf.getmembers() if not m.name.startswith("/") and ".." not in m.name]
            tf.extractall(root, members=safe, filter="data")  # noqa: S202
        subdirs = [d for d in root.iterdir() if d.is_dir()]
        scan_root = subdirs[0] if len(subdirs) == 1 else root
        result = await scan_directory(scan_root)

    # Apply org policy rules to determine verdict
    policy_verdict = "pass"
    try:
        from driftguard.services.policy_engine import apply_policies

        _, policy_verdict = await apply_policies(db, installation_id, result.findings)  # type: ignore[arg-type]
    except Exception as exc:
        log.warning("scan.trigger.policy_failed", extra={"error": str(exc)})

    ref_label = ref or "default"
    analysis_id = await _persist_scan(
        db=db,
        org_id=org_id,
        result=result,
        source=f"{repo_full_name}@{ref_label}",
        ref=ref_label,
        policy_verdict=policy_verdict,
    )
    return {
        "status": "completed",
        "task_id": analysis_id,
        "analysis_id": analysis_id,
        "risk_score": result.risk_score,
        "findings": len(result.findings),
        "message": f"Scan completed for {repo_full_name}@{ref_label}",
    }


@router.get(
    "/{analysis_id}",
    response_model=ScanResultOut,
    summary="Get scan results by analysis ID",
)
async def get_scan(
    analysis_id: str,
    db: AsyncSession = Depends(get_db),
    _auth: str = Depends(require_internal_auth),
) -> ScanResultOut:
    """Retrieve a completed scan result."""
    try:
        analysis = (await db.execute(select(Analysis).where(Analysis.id == analysis_id))).scalar_one_or_none()
    except Exception as exc:
        # Column mismatch (pending migration) — return 503 so frontend shows retry
        raise HTTPException(503, f"Database schema migration pending: {exc!s:.120}") from exc
    if not analysis:
        raise HTTPException(404, "Scan not found")

    # Fetch PR + repo context for display in the UI
    pr = await db.get(PullRequest, analysis.pr_id) if analysis.pr_id else None
    repo = await db.get(Repository, pr.repo_id) if pr else None

    findings_rows = (
        (await db.execute(select(FindingModel).where(FindingModel.analysis_id == analysis_id))).scalars().all()
    )

    findings_out = [
        ScanFindingOut(
            rule_id=f.rule_id or "UNKNOWN",
            severity=f.severity,
            category=f.category or f.type or "general",
            title=f.title or f.message[:80],
            message=f.message,
            file=f.file or f.resource_address,
            line=f.line,
            resource=f.resource_address,
            suggestion=f.suggestion,
            controls=f.controls or [],
        )
        for f in findings_rows
    ]

    duration_ms = (
        int((analysis.finished_at - analysis.started_at).total_seconds() * 1000)
        if analysis.finished_at and analysis.started_at
        else 0
    )

    return ScanResultOut(
        scan_id=analysis.id,
        status=analysis.status,
        risk_score=analysis.risk_score or 0,
        files_scanned=analysis.files_scanned or 0,
        tf_files=analysis.tf_files or 0,
        k8s_files=analysis.k8s_files or 0,
        gha_files=analysis.gha_files or 0,
        critical=sum(1 for f in findings_out if f.severity == "critical"),
        high=sum(1 for f in findings_out if f.severity == "high"),
        medium=sum(1 for f in findings_out if f.severity == "medium"),
        low=sum(1 for f in findings_out if f.severity == "low"),
        findings=findings_out,
        errors=analysis.scan_errors or [],
        duration_ms=duration_ms,
        analysis_id=analysis_id,
        ai_summary=analysis.summary_md,
        repo_full_name=repo.full_name if repo else None,
        pr_number=pr.github_pr_number if pr else None,
        head_sha=pr.head_sha if pr else None,
        created_at=analysis.started_at.isoformat() if analysis.started_at else None,
    )


async def _persist_scan(
    db: AsyncSession,
    org_id: str,
    result: ScanResult,
    source: str,
    ref: str,
    ai_summary: str | None = None,
    policy_verdict: str | None = None,
) -> str:
    """Persist scan results to DB. Returns analysis_id."""
    from datetime import datetime

    now = datetime.now(UTC)

    # Find or create a placeholder repository
    repo = (
        await db.execute(
            select(Repository).where(
                Repository.org_id == org_id,
                Repository.full_name == f"manual/{source}",
            )
        )
    ).scalar_one_or_none()

    if not repo:
        repo = Repository(
            org_id=org_id,
            github_repo_id=abs(hash(f"{org_id}:{source}")) % (2**31),
            full_name=f"manual/{source}",
            default_branch="main",
        )
        db.add(repo)
        await db.flush()

    # Create a placeholder PR
    pr = PullRequest(
        repo_id=repo.id,
        github_pr_number=0,
        head_sha=hashlib.sha256(f"{source}:{now.isoformat()}".encode()).hexdigest()[:40],
        base_sha="0" * 40,
        status="manual",
    )
    db.add(pr)
    await db.flush()

    # Create analysis
    analysis = Analysis(
        pr_id=pr.id,
        status="completed" if not result.errors else "failed",
        started_at=now,
        finished_at=now,
        risk_score=result.risk_score,
        files_scanned=result.files_scanned,
        tf_files=result.tf_files,
        k8s_files=result.k8s_files,
        gha_files=result.gha_files,
        scan_errors=result.errors or None,
        summary_md=ai_summary,
        policy_verdict=policy_verdict,
    )
    db.add(analysis)
    await db.flush()

    # Persist findings
    for finding in result.findings:
        db_finding = FindingModel(
            analysis_id=analysis.id,
            type=str(finding.category.value),
            severity=str(finding.severity.value),
            resource_address=finding.resource or finding.file,
            message=finding.message,
            suggestion=finding.suggestion,
            rule_id=finding.rule_id,
            category=str(finding.category.value),
            title=finding.title,
            file=finding.file,
            line=finding.line,
            controls=list(finding.controls) if finding.controls else None,
        )
        db.add(db_finding)

    # Audit log
    db.add(
        AuditLog(
            org_id=org_id,
            actor="system",
            action="scan.completed",
            target=source,
            payload={"risk_score": result.risk_score, "findings": len(result.findings), "source": source},
        )
    )

    # RuntimeEvent so manual scans appear in the dashboard event feed
    _sev = "critical" if result.risk_score >= 70 else "warn" if result.risk_score >= 40 else "info"
    _crit_high = result.critical + result.high
    _n = len(result.findings)
    _msg = f"Manual scan completed — risk {result.risk_score}/100, {_n} {'finding' if _n == 1 else 'findings'}"
    if _crit_high:
        _msg += f", {_crit_high} critical/high"
    db.add(
        RuntimeEvent(
            org_id=org_id,
            repo_id=repo.id,
            analysis_id=analysis.id,
            event_type="scan.completed",
            severity=_sev,
            source="manual",
            message=_msg,
            metadata_={"risk_score": result.risk_score, "findings": len(result.findings), "source": source},
        )
    )

    await db.commit()
    return analysis.id


def _to_response(result: ScanResult, duration_ms: int, analysis_id: str | None) -> ScanResultOut:
    from driftguard.services.scanner.policy_config import evaluate_policy_gate

    gate_info = evaluate_policy_gate(result)
    return ScanResultOut(
        scan_id=analysis_id or "local",
        status="completed" if not result.errors else "failed",
        risk_score=result.risk_score,
        files_scanned=result.files_scanned,
        tf_files=result.tf_files,
        k8s_files=result.k8s_files,
        gha_files=result.gha_files,
        critical=result.critical,
        high=result.high,
        medium=result.medium,
        low=result.low,
        findings=[
            ScanFindingOut(
                rule_id=f.rule_id,
                severity=str(f.severity.value),
                category=str(f.category.value),
                title=f.title,
                message=f.message,
                file=f.file,
                line=f.line,
                resource=f.resource,
                suggestion=f.suggestion,
                controls=f.controls,
                compliance=f.compliance,
                autofix_patch=f.autofix_patch,
                autofix_replacement=f.autofix_replacement,
                docs_url=f.docs_url,
            )
            for f in result.findings
        ],
        errors=result.errors,
        duration_ms=duration_ms,
        blast_radius=result.blast_radius.to_dict(),
        gate=gate_info["gate"],
        analysis_id=analysis_id,
        ai_summary=None,
    )


@playground_router.get("/rules", summary="List all built-in DriftGuard static & AST rules")
async def list_scanner_rules() -> list[dict]:
    from driftguard.services.scanner.rules.registry import get_all_rules

    return get_all_rules()


@playground_router.post(
    "/scan",
    response_model=ScanResultOut,
    summary="Zero-login in-memory AST + policy + blast-radius sandbox scan",
)
async def scan_playground(
    body: PlaygroundScanRequest,
    _rl: None = Depends(rate_limit(per_minute=30, per_hour=300)),
) -> ScanResultOut:
    from driftguard.services.scanner.blast_radius import compute_blast_radius_from_plan
    from driftguard.services.scanner.engine import scan_snippets
    from driftguard.services.scanner.policy_config import evaluate_policy_gate, parse_policy_yaml

    if len(body.files) > 25:
        raise HTTPException(400, "Playground accepts at most 25 files")
    if sum(len(v) for v in body.files.values()) > 512 * 1024:
        raise HTTPException(413, "Playground payload exceeds 512KB")

    started = time.monotonic()
    policy_cfg = parse_policy_yaml(body.policy_yaml) if body.policy_yaml else None
    result = scan_snippets(body.files, policy_config=policy_cfg)
    if body.plan_json and isinstance(body.plan_json, dict) and not result.blast_radius.nodes:
        result.blast_radius = compute_blast_radius_from_plan(body.plan_json)

    duration_ms = int((time.monotonic() - started) * 1000)
    resp = _to_response(result, duration_ms, analysis_id="playground")
    resp.gate = evaluate_policy_gate(result, policy_cfg)["gate"]
    return resp

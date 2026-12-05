from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from driftguard.api.deps import require_internal_auth
from driftguard.core.db import get_db
from driftguard.db.models import Analysis, Finding, Organization, PullRequest, Repository

router = APIRouter()


@router.get("")
async def list_analyses(
    repo_id: str | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    _auth: str = Depends(require_internal_auth),
) -> list[dict]:
    stmt = (
        select(Analysis, PullRequest, Repository)
        .join(PullRequest, Analysis.pr_id == PullRequest.id)
        .join(Repository, PullRequest.repo_id == Repository.id)
        .order_by(Analysis.started_at.desc().nulls_last())
        .limit(limit)
        .offset(offset)
    )
    if repo_id:
        stmt = stmt.where(Repository.id == repo_id)

    result = await db.execute(stmt)
    return [
        {
            "id": a.id,
            "status": a.status,
            "risk_score": a.risk_score,
            "policy_verdict": a.policy_verdict,
            "cost_delta_cents": a.cost_delta_cents,
            "files_scanned": a.files_scanned or 0,
            "pr_number": p.github_pr_number,
            "head_sha": p.head_sha,
            "repo_full_name": r.full_name,
            "started_at": a.started_at.isoformat() if a.started_at else None,
            "finished_at": a.finished_at.isoformat() if a.finished_at else None,
            "created_at": a.started_at.isoformat() if a.started_at else None,
        }
        for a, p, r in result.all()
    ]


@router.get("/{analysis_id}")
async def get_analysis(
    analysis_id: str,
    installation_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db),
    _auth: str = Depends(require_internal_auth),
) -> dict:
    a = await db.get(Analysis, analysis_id)
    if not a:
        raise HTTPException(404)

    pr = await db.get(PullRequest, a.pr_id) if a.pr_id else None
    repo = await db.get(Repository, pr.repo_id) if pr else None

    if installation_id is not None:
        org = await db.get(Organization, repo.org_id) if repo else None
        if not org or org.github_installation_id != installation_id:
            raise HTTPException(404, "analysis not found")

    findings_rows = (await db.execute(select(Finding).where(Finding.analysis_id == analysis_id))).scalars().all()

    critical = sum(1 for f in findings_rows if f.severity == "critical")
    high = sum(1 for f in findings_rows if f.severity == "high")
    duration_ms = int((a.finished_at - a.started_at).total_seconds() * 1000) if a.finished_at and a.started_at else None

    return {
        "id": a.id,
        "status": a.status,
        "cost_delta_cents": a.cost_delta_cents,
        "risk_score": a.risk_score,
        "summary_md": a.summary_md,
        "ai_summary": a.summary_md,
        "repo_full_name": repo.full_name if repo else None,
        "pr_number": pr.github_pr_number if pr else None,
        "head_sha": pr.head_sha if pr else None,
        "started_at": a.started_at.isoformat() if a.started_at else None,
        "finished_at": a.finished_at.isoformat() if a.finished_at else None,
        "files_scanned": a.files_scanned or 0,
        "critical": critical,
        "high": high,
        "duration_ms": duration_ms,
        "policy_verdict": a.policy_verdict,
        "errors": a.scan_errors or [],
        "findings": [
            {
                "type": f.type,
                "severity": f.severity,
                "resource": f.resource_address,
                "message": f.message,
                "suggestion": f.suggestion,
                "rule_id": f.rule_id,
                "category": f.category or f.type,
                "title": f.title,
                "file": f.file,
                "line": f.line,
                "controls": f.controls or [],
            }
            for f in findings_rows
        ],
    }

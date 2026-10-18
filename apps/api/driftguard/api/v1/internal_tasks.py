from fastapi import APIRouter, Header, HTTPException, Request

from driftguard.services import cloud_tasks
from driftguard.workers.analyzer import enqueue_pr_analysis, enqueue_pr_merged

router = APIRouter()

_PR_HANDLERS = {
    "analysis": enqueue_pr_analysis,
    "merged": enqueue_pr_merged,
}


@router.post("/internal/tasks/github-pr", include_in_schema=False)
async def run_github_pr_task(request: Request, authorization: str | None = Header(None)):
    if not await cloud_tasks.verify_caller(authorization, "github-pr"):
        raise HTTPException(403, "forbidden")
    body = await request.json()
    handler = _PR_HANDLERS.get(body.get("kind"))
    if handler is None or not isinstance(body.get("payload"), dict):
        # 2xx so Cloud Tasks drops it instead of retrying a malformed task.
        return {"ok": False, "error": "unknown task"}
    await handler(body["payload"])
    return {"ok": True}

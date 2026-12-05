"""Task polling must not disclose worker exceptions or connection credentials."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from driftguard.api.v1.scans import get_task_status


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["FAILURE", "REVOKED"])
async def test_worker_failure_is_sanitized(state):
    result = SimpleNamespace(state=state, result=RuntimeError("redis://secret@private-host"))
    with patch("driftguard.worker.app.celery_app.AsyncResult", return_value=result):
        response = await get_task_status("task", _auth="test")
    assert response == {"state": "failed", "error": "Scan failed. Please retry or contact support."}


@pytest.mark.asyncio
async def test_backend_failure_is_sanitized():
    with patch("driftguard.worker.app.celery_app.AsyncResult", side_effect=RuntimeError("secret")):
        response = await get_task_status("task", _auth="test")
    assert response == {"state": "unknown", "error": "Scan status temporarily unavailable"}


@pytest.mark.asyncio
@pytest.mark.parametrize("state, expected", [("PENDING", "pending"), ("STARTED", "started")])
async def test_nonterminal_status_preserved(state, expected):
    with patch("driftguard.worker.app.celery_app.AsyncResult", return_value=SimpleNamespace(state=state)):
        assert await get_task_status("task", _auth="test") == {"state": expected}


@pytest.mark.asyncio
async def test_scoped_task_unwraps_only_for_owner():
    from driftguard.api.v1.scans import _scoped_task_id

    token = _scoped_task_id("worker-task", 42)
    with patch("driftguard.worker.app.celery_app.AsyncResult", return_value=SimpleNamespace(state="PENDING")) as result:
        assert await get_task_status(token, installation_id=42, _auth="test") == {"state": "pending"}
        result.assert_called_once_with("worker-task")


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["foreign", "tampered", "legacy", "unicode"])
async def test_scoped_task_denies_before_reading_result(kind):
    from fastapi import HTTPException

    from driftguard.api.v1.scans import _scoped_task_id

    token = _scoped_task_id("worker-task", 42)
    if kind == "tampered":
        token = token.replace("worker-task", "other-task")
    if kind == "unicode":
        token = token.replace("worker-task", "tarefa-ç")
    if kind == "legacy":
        token = "worker-task"
    with patch("driftguard.worker.app.celery_app.AsyncResult") as result:
        with pytest.raises(HTTPException) as error:
            await get_task_status(token, installation_id=43 if kind == "foreign" else 42, _auth="test")
        assert error.value.status_code == 404
        result.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [{"status": "error", "reason": "internal archive path"}, {}, None, "unexpected"])
async def test_finished_task_without_analysis_reports_failure(payload):
    result = SimpleNamespace(state="SUCCESS", result=payload)
    with patch("driftguard.worker.app.celery_app.AsyncResult", return_value=result):
        response = await get_task_status("task", _auth="test")
    assert response == {"state": "failed", "error": "Scan failed. Please retry or contact support."}

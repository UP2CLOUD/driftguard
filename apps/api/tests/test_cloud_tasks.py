import base64
import hashlib
import hmac
import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from driftguard.api.v1 import internal_tasks
from driftguard.core.config import Settings, settings
from driftguard.core.db import get_db
from driftguard.main import app
from driftguard.services import cloud_tasks

QUEUE = "projects/p/locations/europe-west1/queues/driftguard-analysis"
SA = "driftguard-runtime@p.iam.gserviceaccount.com"
API_URL = "https://driftguard-api-123.europe-west1.run.app"

PR_PAYLOAD = {
    "action": "opened",
    "installation": {"id": 123},
    "repository": {"full_name": "acme/infra"},
    "pull_request": {"number": 7, "head": {"sha": "abc123"}},
}


@pytest.fixture
def tasks_enabled(monkeypatch):
    monkeypatch.setattr(settings, "cloud_tasks_queue", QUEUE)
    monkeypatch.setattr(settings, "cloud_tasks_service_account", SA)
    monkeypatch.setattr(settings, "api_public_url", API_URL)
    monkeypatch.setattr(cloud_tasks, "_access_token", None)


@pytest.fixture
def db_override():
    session = AsyncMock()
    session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None)))

    async def _override():
        yield session

    app.dependency_overrides[get_db] = _override
    yield
    app.dependency_overrides.pop(get_db, None)


async def _post_signed_webhook(payload: dict) -> httpx.Response:
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(b"test-secret", body, hashlib.sha256).hexdigest()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.post(
            "/api/v1/webhooks/github",
            content=body,
            headers={"X-GitHub-Event": "pull_request", "X-Hub-Signature-256": sig, "Content-Type": "application/json"},
        )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "postgresql://u:p@ep-x-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require",
            "postgresql+asyncpg://u:p@ep-x-pooler.eu-central-1.aws.neon.tech/neondb?ssl=require",
        ),
        ("postgres://u:p@h:5432/db", "postgresql+asyncpg://u:p@h:5432/db"),
        ("postgresql+asyncpg://u:p@h/db", "postgresql+asyncpg://u:p@h/db"),
    ],
)
def test_database_url_normalized_for_asyncpg(raw, expected):
    assert Settings(database_url=raw).database_url == expected


def test_disabled_without_full_config(monkeypatch):
    monkeypatch.setattr(settings, "cloud_tasks_queue", QUEUE)
    monkeypatch.setattr(settings, "cloud_tasks_service_account", "")
    assert cloud_tasks.enabled() is False


@pytest.mark.asyncio
async def test_enqueue_creates_oidc_signed_http_task(tasks_enabled, monkeypatch):
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "metadata.google.internal":
            assert request.headers["Metadata-Flavor"] == "Google"
            return httpx.Response(200, json={"access_token": "test-access-token", "expires_in": 3599})
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["Authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"name": f"{QUEUE}/tasks/42"})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        cloud_tasks.httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw)
    )

    name = await cloud_tasks.enqueue("github-pr", {"kind": "analysis", "payload": PR_PAYLOAD})

    assert name == f"{QUEUE}/tasks/42"
    assert seen["url"] == f"https://cloudtasks.googleapis.com/v2/{QUEUE}/tasks"
    assert seen["auth"] == "Bearer test-access-token"
    http_request = seen["body"]["task"]["httpRequest"]
    target = f"{API_URL}/api/v1/internal/tasks/github-pr"
    assert http_request["url"] == target
    assert http_request["oidcToken"] == {"serviceAccountEmail": SA, "audience": target}
    assert json.loads(base64.b64decode(http_request["body"])) == {"kind": "analysis", "payload": PR_PAYLOAD}


@pytest.mark.asyncio
async def test_webhook_enqueues_cloud_task_when_enabled(tasks_enabled, monkeypatch, db_override):
    monkeypatch.setattr(settings, "github_webhook_secret", "test-secret")
    enqueue = AsyncMock(return_value="task")
    monkeypatch.setattr(cloud_tasks, "enqueue", enqueue)
    with patch("driftguard.api.v1.webhooks.enqueue_pr_analysis") as inline:
        r = await _post_signed_webhook(PR_PAYLOAD)
    assert r.status_code == 200
    enqueue.assert_awaited_once_with("github-pr", {"kind": "analysis", "payload": PR_PAYLOAD})
    inline.assert_not_called()


@pytest.mark.asyncio
async def test_webhook_falls_back_inline_when_enqueue_fails(tasks_enabled, monkeypatch, db_override):
    monkeypatch.setattr(settings, "github_webhook_secret", "test-secret")
    monkeypatch.setattr(cloud_tasks, "enqueue", AsyncMock(side_effect=httpx.ConnectError("down")))
    with patch("driftguard.api.v1.webhooks.enqueue_pr_analysis") as inline:
        r = await _post_signed_webhook(PR_PAYLOAD)
    assert r.status_code == 200
    inline.assert_called_once_with(PR_PAYLOAD)


@pytest.mark.asyncio
async def test_internal_task_rejects_unauthenticated(tasks_enabled):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post("/api/v1/internal/tasks/github-pr", json={"kind": "analysis", "payload": PR_PAYLOAD})
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_internal_task_runs_handler_inside_request(tasks_enabled, monkeypatch):
    monkeypatch.setattr(cloud_tasks, "verify_caller", AsyncMock(return_value=True))
    handler = AsyncMock()
    monkeypatch.setitem(internal_tasks._PR_HANDLERS, "analysis", handler)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post(
            "/api/v1/internal/tasks/github-pr",
            json={"kind": "analysis", "payload": PR_PAYLOAD},
            headers={"Authorization": "Bearer t"},
        )
    assert r.status_code == 200
    assert r.json() == {"ok": True}
    handler.assert_awaited_once_with(PR_PAYLOAD)


@pytest.mark.asyncio
async def test_internal_task_drops_unknown_kind_without_retry(tasks_enabled, monkeypatch):
    monkeypatch.setattr(cloud_tasks, "verify_caller", AsyncMock(return_value=True))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post(
            "/api/v1/internal/tasks/github-pr",
            json={"kind": "nope", "payload": {}},
            headers={"Authorization": "Bearer t"},
        )
    assert r.status_code == 200
    assert r.json()["ok"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("claims", "expected"),
    [
        ({"email": SA, "email_verified": True}, True),
        ({"email": "attacker@evil.iam.gserviceaccount.com", "email_verified": True}, False),
        ({"email": SA, "email_verified": False}, False),
    ],
)
async def test_verify_caller_pins_service_account(tasks_enabled, monkeypatch, claims, expected):
    seen = {}

    def fake_verify(token, audience):
        seen["audience"] = audience
        return claims

    monkeypatch.setattr(cloud_tasks, "_verify_id_token", fake_verify)
    assert await cloud_tasks.verify_caller("Bearer tok", "github-pr") is expected
    assert seen["audience"] == f"{API_URL}/api/v1/internal/tasks/github-pr"


@pytest.mark.asyncio
async def test_verify_caller_rejects_invalid_token(tasks_enabled, monkeypatch):
    def boom(token, audience):
        raise ValueError("Token has wrong audience")

    monkeypatch.setattr(cloud_tasks, "_verify_id_token", boom)
    assert await cloud_tasks.verify_caller("Bearer tok", "github-pr") is False

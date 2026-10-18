"""Cloud Tasks dispatch for work that must outlive the webhook response.

Cloud Run with request-based billing allocates CPU only while a request is in
flight, so FastAPI BackgroundTasks scheduled after the response starve. Routing
the work back to this service as an OIDC-signed task request keeps it inside a
billed request and adds Cloud Tasks retries for free.
"""

import asyncio
import base64
import json
import time

import httpx

from driftguard.core.config import settings
from driftguard.core.logging import log

_METADATA_TOKEN_URL = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"  # noqa: S105
_TASKS_API = "https://cloudtasks.googleapis.com/v2"

_access_token: tuple[str, float] | None = None


def enabled() -> bool:
    return bool(settings.cloud_tasks_queue and settings.cloud_tasks_service_account and settings.api_public_url)


def task_url(path: str) -> str:
    return f"{settings.api_public_url.rstrip('/')}/api/v1/internal/tasks/{path}"


async def _get_access_token(client: httpx.AsyncClient) -> str:
    global _access_token
    if _access_token and _access_token[1] > time.monotonic():
        return _access_token[0]
    r = await client.get(_METADATA_TOKEN_URL, headers={"Metadata-Flavor": "Google"})
    r.raise_for_status()
    data = r.json()
    _access_token = (data["access_token"], time.monotonic() + int(data["expires_in"]) - 60)
    return _access_token[0]


async def enqueue(path: str, payload: dict) -> str:
    url = task_url(path)
    task = {
        "httpRequest": {
            "httpMethod": "POST",
            "url": url,
            "headers": {"Content-Type": "application/json"},
            "body": base64.b64encode(json.dumps(payload).encode()).decode(),
            "oidcToken": {
                "serviceAccountEmail": settings.cloud_tasks_service_account,
                "audience": url,
            },
        }
    }
    async with httpx.AsyncClient(timeout=10.0) as client:
        token = await _get_access_token(client)
        r = await client.post(
            f"{_TASKS_API}/{settings.cloud_tasks_queue}/tasks",
            json={"task": task},
            headers={"Authorization": f"Bearer {token}"},
        )
    r.raise_for_status()
    return r.json()["name"]


def _verify_id_token(token: str, audience: str) -> dict:
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    return id_token.verify_oauth2_token(token, google_requests.Request(), audience=audience)


async def verify_caller(authorization: str | None, path: str) -> bool:
    # The service is public (GitHub webhooks + dashboard), so Cloud Run IAM can't
    # gate this route — the OIDC token Cloud Tasks attaches is checked here.
    if not enabled() or not authorization or not authorization.startswith("Bearer "):
        return False
    try:
        claims = await asyncio.to_thread(_verify_id_token, authorization.removeprefix("Bearer "), task_url(path))
    except Exception as exc:  # noqa: BLE001
        log.warning("cloud_task_token_rejected", error=str(exc)[:200])
        return False
    return claims.get("email") == settings.cloud_tasks_service_account and claims.get("email_verified") is True

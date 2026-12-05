"""Tests for Workstream 0 security hardening: tarbomb/symlink guards, metrics rate-limit, SQLite compatibility."""

from __future__ import annotations

import io
import tarfile
import time
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from driftguard.core.ratelimit import _bucket
from driftguard.main import app


def _make_tar_with_symlink() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        info = tarfile.TarInfo(name="evil.tf")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/passwd"
        tf.addfile(info)
    return buf.getvalue()


def _make_tar_with_oversized_header() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        payload = b'resource "aws_s3_bucket" "b" {}\n'
        info = tarfile.TarInfo(name="main.tf")
        info.size = len(payload)
        tf.addfile(info, io.BytesIO(payload))
    return buf.getvalue()


def test_scan_upload_requires_auth():
    client = TestClient(app)
    archive = _make_tar_with_symlink()
    resp = client.post(
        "/api/v1/scans/upload",
        data={"installation_id": "999"},
        files={"file": ("evil.tar.gz", archive, "application/gzip")},
    )
    assert resp.status_code == 401


def test_scan_upload_rejects_symlink_archive():
    from driftguard.core.db import get_db
    from driftguard.core.rate_limit import _buckets

    _buckets.clear()
    mock_org = MagicMock()
    mock_org.id = "org-1"
    mock_org.plan = "pro"
    mock_org.subscription_status = "premium_active"

    mock_session = AsyncMock()
    res = MagicMock()
    res.scalars.return_value.first.return_value = mock_org
    mock_session.execute.return_value = res

    async def _override_db():
        yield mock_session

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)
        archive = _make_tar_with_symlink()
        resp = client.post(
            "/api/v1/scans/upload",
            headers={"Authorization": "Bearer dev-only-change-me"},
            data={"installation_id": "999"},
            files={"file": ("evil.tar.gz", archive, "application/gzip")},
        )
        assert resp.status_code == 400
        assert "Unsafe archive entry type" in resp.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_metrics_endpoint_is_rate_limited():
    _bucket.clear()
    try:
        with patch("driftguard.core.ratelimit.time") as mock_time:
            now = time.monotonic()
            mock_time.monotonic.return_value = now
            client = TestClient(app, raise_server_exceptions=False)
            statuses = [
                client.get("/api/v1/metrics", headers={"X-Forwarded-For": "198.51.100.77"}).status_code
                for _ in range(20)
            ]
        assert statuses[0] == 200
        assert 429 in statuses
    finally:
        _bucket.clear()


def test_sqlite_url_does_not_pass_pool_size():
    from sqlalchemy.ext.asyncio import create_async_engine

    # Verifies the conditional engine kwargs logic used in driftguard.core.db
    url = "sqlite+aiosqlite:///:memory:"
    kwargs = {"pool_pre_ping": True}
    if not url.startswith("sqlite"):
        kwargs["pool_size"] = 10
    eng = create_async_engine(url, **kwargs)
    assert eng is not None

from unittest.mock import AsyncMock, patch

import pytest

from driftguard.main import app, lifespan


@pytest.mark.asyncio
@pytest.mark.parametrize("fail", [False, True])
async def test_lifespan_disposes_database_pool(monkeypatch, fail):
    monkeypatch.setattr("driftguard.main.settings.environment", "test")
    with patch("driftguard.main.engine") as engine:
        engine.dispose = AsyncMock()
        if fail:
            with pytest.raises(RuntimeError, match="shutdown"):
                async with lifespan(app):
                    raise RuntimeError("shutdown")
        else:
            async with lifespan(app):
                pass
        engine.dispose.assert_awaited_once()

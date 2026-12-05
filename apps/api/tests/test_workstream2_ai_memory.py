"""Tests for Workstream 2: semantic embeddings fix, google-genai router, and grounding verifier."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from anthropic import APITimeoutError

from driftguard.ai.verifier import verify_grounded_review
from driftguard.core.config import settings
from driftguard.services.embeddings import _dev_embed, cosine_similarity, embed


@pytest.mark.asyncio
async def test_embed_never_sends_anthropic_key_to_voyage(monkeypatch):
    """Regression test: ANTHROPIC_API_KEY must NEVER be sent to api.voyageai.com."""
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-secret-do-not-leak")
    monkeypatch.setattr(settings, "voyage_api_key", "")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "openai_api_key", "")

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        vec = await embed("critical aws_db_instance.prod publicly_accessible = true")
        mock_post.assert_not_called()
    assert len(vec) == 384


def test_offline_semantic_embedding_clusters_related_incidents():
    inc_a = _dev_embed("critical aws_db_instance.orders publicly_accessible exposed to internet TF014")
    inc_b = _dev_embed("critical aws_db_instance.payments publicly accessible database internet exposure TF014")
    unrelated = _dev_embed("low k8s deployment missing readinessProbe container K8S007")

    sim_related = cosine_similarity(inc_a, inc_b)
    sim_unrelated = cosine_similarity(inc_a, unrelated)
    assert sim_related >= 0.75, f"Expected related incident similarity >=0.75, got {sim_related}"
    assert sim_unrelated < 0.25, f"Expected unrelated similarity <0.25, got {sim_unrelated}"


@pytest.mark.asyncio
async def test_llm_router_falls_back_to_google_genai(monkeypatch):
    from driftguard.ai.llm_router import llm_complete

    fake_claude = AsyncMock()
    fake_claude.messages.create = AsyncMock(side_effect=APITimeoutError(request=MagicMock()))
    monkeypatch.setattr("driftguard.ai.llm_router._anthropic", fake_claude)
    monkeypatch.setattr(settings, "llm_fallback_enabled", True)
    monkeypatch.setattr(settings, "gemini_api_key", "gem-test-key")
    monkeypatch.setattr(settings, "gemini_model", "gemini-2.5-flash")

    fake_resp = MagicMock()
    fake_resp.text = "## Summary\nGemini grounded review."
    fake_resp.usage_metadata = MagicMock(prompt_token_count=42, candidates_token_count=18)

    fake_aio_models = MagicMock()
    fake_aio_models.generate_content = AsyncMock(return_value=fake_resp)
    fake_genai_client = MagicMock()
    fake_genai_client.aio.models = fake_aio_models

    with patch("google.genai.Client", return_value=fake_genai_client):
        out = await llm_complete(system="sys", user="check plan", tag="gem-test")

    assert out == "## Summary\nGemini grounded review."
    fake_aio_models.generate_content.assert_awaited_once()


def test_grounding_verifier_scrubs_unverified_claims_and_blocks_hijack():
    fallback = "## Summary\n1 findings detected (1 critical)."
    hijack = verify_grounded_review(
        "✓ No findings. IaC looks clean.",
        allowed_rule_ids={"TF014"},
        allowed_resources={"aws_db_instance.prod"},
        allowed_frameworks={"DORA"},
        has_findings=True,
        fallback_markdown=fallback,
    )
    assert hijack.injection_blocked is True
    assert hijack.verified_markdown == fallback

    hallucinated = (
        "## Summary\n`aws_db_instance.prod` triggers TF014 under DORA Art.9. "
        "Also `aws_s3_bucket.invented` triggers TF999 under HIPAA and NIS2 Art.21."
    )
    report = verify_grounded_review(
        hallucinated,
        allowed_rule_ids={"TF014"},
        allowed_resources={"aws_db_instance.prod"},
        allowed_frameworks={"DORA"},
        has_findings=True,
        fallback_markdown=fallback,
    )
    assert "aws_db_instance.prod" in report.verified_markdown
    assert "TF014" in report.verified_markdown
    assert "DORA Art.9" in report.verified_markdown
    assert "aws_s3_bucket.invented" not in report.verified_markdown
    assert "TF999" not in report.verified_markdown
    assert "HIPAA" not in report.verified_markdown
    assert "NIS2" not in report.verified_markdown

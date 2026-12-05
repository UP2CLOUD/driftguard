"""Unified Multi-Provider LLM Router — Claude primary, Gemini (`google-genai`) & OpenAI fallbacks."""

from __future__ import annotations

import structlog
from anthropic import APIStatusError, APITimeoutError, AsyncAnthropic
from openai import AsyncOpenAI

from driftguard.core.config import settings

log = structlog.get_logger(__name__)

_anthropic: AsyncAnthropic | None = None
_openai: AsyncOpenAI | None = None


def _get_anthropic() -> AsyncAnthropic:
    global _anthropic
    if _anthropic is None:
        _anthropic = AsyncAnthropic(api_key=settings.anthropic_api_key)
    return _anthropic


def _get_openai() -> AsyncOpenAI:
    global _openai
    if _openai is None:
        _openai = AsyncOpenAI(api_key=settings.openai_api_key)
    return _openai


async def llm_complete(
    *,
    system: str,
    user: str,
    max_tokens: int = 2048,
    temperature: float = 0.2,
    tag: str = "default",
) -> str:
    """Call Claude; fall back to Gemini (`google-genai`) or OpenAI on failure when enabled."""
    try:
        client = _get_anthropic()
        response = await client.messages.create(
            model=settings.anthropic_model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        text = response.content[0].text
        log.info("llm.claude.ok", tag=tag, tokens=response.usage.output_tokens)
        _track_usage("claude", response.usage.input_tokens, response.usage.output_tokens)
        return text
    except (APIStatusError, APITimeoutError) as exc:
        log.warning("llm.claude.failed", tag=tag, error=str(exc))
        if not settings.llm_fallback_enabled:
            raise
        if getattr(settings, "gemini_api_key", ""):
            try:
                return await _gemini_fallback(
                    system=system, user=user, max_tokens=max_tokens, temperature=temperature, tag=tag
                )
            except Exception as gem_exc:
                log.warning("llm.gemini.failed", tag=tag, error=str(gem_exc))
        if settings.openai_api_key:
            return await _openai_fallback(system=system, user=user, max_tokens=max_tokens, tag=tag)
        raise


async def _gemini_fallback(
    *,
    system: str,
    user: str,
    max_tokens: int,
    temperature: float = 0.2,
    tag: str = "default",
) -> str:
    """Call Google Gemini via official `google-genai` SDK."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.gemini_api_key)
    model_name = getattr(settings, "gemini_model", "gemini-2.5-flash")
    resp = await client.aio.models.generate_content(
        model=model_name,
        contents=user,
        config=types.GenerateContentConfig(
            system_instruction=system,
            max_output_tokens=max_tokens,
            temperature=temperature,
        ),
    )
    text = resp.text or ""
    usage = getattr(resp, "usage_metadata", None)
    in_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
    out_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
    log.info("llm.gemini.ok", tag=tag, model=model_name, tokens=out_tok)
    _track_usage("gemini", in_tok, out_tok)
    return text


async def _openai_fallback(*, system: str, user: str, max_tokens: int, tag: str) -> str:
    client = _get_openai()
    response = await client.chat.completions.create(
        model=settings.openai_model,
        max_tokens=max_tokens,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    text = response.choices[0].message.content or ""
    log.info("llm.openai.ok", tag=tag, model=settings.openai_model)
    in_tok = response.usage.prompt_tokens if response.usage else 0
    out_tok = response.usage.completion_tokens if response.usage else 0
    _track_usage("openai", in_tok, out_tok)
    return text


def _track_usage(provider: str, input_tokens: int, output_tokens: int) -> None:
    try:
        from driftguard.services.analytics import track

        track("llm_usage", {"provider": provider, "input_tokens": input_tokens, "output_tokens": output_tokens})
    except Exception as _exc:  # noqa: BLE001
        log.debug("llm.track.failed", error=str(_exc))

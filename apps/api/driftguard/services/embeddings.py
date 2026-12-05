"""Semantic Embedding Service — 384-d vectors for Institutional Memory Recall.

Provider order:
  1. Google Gemini (`GEMINI_API_KEY` via `google-genai`, Matryoshka-normalized to 384-d)
  2. Voyage AI (`VOYAGE_API_KEY` — dedicated key, NEVER `ANTHROPIC_API_KEY`)
  3. OpenAI (`OPENAI_API_KEY` — `text-embedding-3-small`, `dimensions=384`)
  4. Offline Semantic Feature-Hashing (`_dev_embed`) — subword + IaC resource/domain
     stemming + signed feature hashing so offline/self-hosted recall genuinely
     clusters similar infrastructure incidents without external API keys.
"""

from __future__ import annotations

import hashlib
import math
import re

import httpx
import structlog

from driftguard.core.config import settings

log = structlog.get_logger(__name__)

EMBED_DIM = 384

_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "this",
        "that",
        "from",
        "into",
        "are",
        "was",
        "has",
        "have",
        "not",
        "all",
        "may",
        "can",
    }
)

_DOMAIN_STEMS: tuple[tuple[str, str], ...] = (
    ("publicly", "public"),
    ("accessible", "access"),
    ("encrypted", "encrypt"),
    ("encryption", "encrypt"),
    ("unencrypted", "encrypt"),
    ("deletion", "delete"),
    ("deleted", "delete"),
    ("destroying", "destroy"),
    ("privileged", "privilege"),
    ("permissions", "permission"),
    ("wildcard", "star_wild"),
    ("security", "sec"),
    ("exposure", "public"),
    ("exposed", "public"),
    ("bucket", "storage_bucket"),
    ("database", "db_store"),
    ("rds", "db_store"),
)


def _has_key(attr: str) -> bool:
    val = getattr(settings, attr, "")
    return isinstance(val, str) and bool(val.strip())


async def embed(text: str) -> list[float]:
    """Return a unit-normalized 384-d embedding vector for `text`."""
    if _has_key("gemini_api_key"):
        try:
            return await _gemini_embed(text)
        except Exception as exc:
            log.warning("embed.gemini.failed", error=str(exc))

    if _has_key("voyage_api_key"):
        try:
            return await _voyage_embed(text)
        except Exception as exc:
            log.warning("embed.voyage.failed", error=str(exc))

    if _has_key("openai_api_key"):
        try:
            return await _openai_embed(text)
        except Exception as exc:
            log.warning("embed.openai.failed", error=str(exc))

    return _dev_embed(text)


async def _gemini_embed(text: str) -> list[float]:
    from google import genai

    client = genai.Client(api_key=settings.gemini_api_key)
    model_name = getattr(settings, "gemini_embedding_model", "gemini-embedding-001")
    resp = await client.aio.models.embed_content(model=model_name, contents=text[:8192])
    embeddings = getattr(resp, "embeddings", None) or []
    if not embeddings:
        raise RuntimeError("Empty Gemini embedding response")
    values = list(embeddings[0].values or [])
    return _truncate_normalize(values, EMBED_DIM)


async def _voyage_embed(text: str) -> list[float]:
    """Voyage-3-lite — requires dedicated `VOYAGE_API_KEY`, truncated & normalized to 384-d."""
    if not settings.voyage_api_key:
        raise RuntimeError("VOYAGE_API_KEY not configured")
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            "https://api.voyageai.com/v1/embeddings",
            headers={"Authorization": f"Bearer {settings.voyage_api_key}"},
            json={"model": "voyage-3-lite", "input": [text[:8192]]},
        )
        resp.raise_for_status()
        vec = resp.json()["data"][0]["embedding"]
        return _truncate_normalize(vec, EMBED_DIM)


async def _openai_embed(text: str) -> list[float]:
    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=settings.openai_api_key)
    resp = await client.embeddings.create(
        model="text-embedding-3-small",
        input=text[:8192],
        dimensions=EMBED_DIM,
    )
    vec = list(resp.data[0].embedding)
    return _truncate_normalize(vec, EMBED_DIM)


def _truncate_normalize(vec: list[float], dim: int) -> list[float]:
    v = [float(x) for x in vec[:dim]]
    norm = math.sqrt(sum(x * x for x in v))
    if norm == 0.0:
        return v
    return [x / norm for x in v]


def _hash_feature(feature: str, weight: float, vec: list[float]) -> None:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    idx = int.from_bytes(digest[:4], "little") % EMBED_DIM
    sign = 1.0 if (digest[4] & 1) == 0 else -1.0
    vec[idx] += sign * weight

    # Project onto a second orthogonal coordinate to reduce collision variance
    idx2 = int.from_bytes(digest[4:], "little") % EMBED_DIM
    sign2 = 1.0 if (digest[0] & 2) == 0 else -1.0
    vec[idx2] += sign2 * (weight * 0.5)


def _stem(tok: str) -> str:
    for src, dst in _DOMAIN_STEMS:
        if tok == src:
            return dst
    if len(tok) > 5 and tok.endswith("ing"):
        return tok[:-3]
    if len(tok) > 4 and tok.endswith("ed"):
        return tok[:-2]
    if len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def _dev_embed(text: str) -> list[float]:
    """Deterministic, semantically meaningful 384-d feature-hashed IaC embedding."""
    trimmed = text[:8192].strip()
    if not trimmed:
        # Return deterministic unit basis vector so empty strings stay normalized
        empty_vec = [0.0] * EMBED_DIM
        empty_vec[0] = 1.0
        return empty_vec

    vec = [0.0] * EMBED_DIM
    lower = trimmed.lower()

    # 1. High-weight IaC resource types & rule codes (e.g. aws_s3_bucket, tf014)
    for res_match in re.finditer(r"\b(?:aws|google|gcp|azurerm|k8s|gha)_[a-z0-9_]+\b", lower):
        rtype = res_match.group(0)
        _hash_feature(f"rtype:{rtype}", 3.5, vec)
        for sub in rtype.split("_"):
            if len(sub) >= 2:
                _hash_feature(f"rsub:{_stem(sub)}", 1.8, vec)

    for rule_match in re.finditer(r"\b(?:tf\d{3}|k8s\d{3}|gha\d{3}|ckv_[a-z0-9_]+|iac-pi-\d{3})\b", lower):
        _hash_feature(f"rule:{rule_match.group(0)}", 3.0, vec)

    # 2. Word unigrams & bigrams (splitting snake_case & dots)
    raw_words = [w for w in re.findall(r"[a-z0-9]+", lower) if len(w) >= 2 and w not in _STOPWORDS]
    stems = [_stem(w) for w in raw_words[:250]]
    for st in stems:
        _hash_feature(f"w:{st}", 1.5, vec)

    for i in range(len(stems) - 1):
        _hash_feature(f"bg:{stems[i]}_{stems[i + 1]}", 1.1, vec)

    # 3. Character 4-grams for morphological / typo resilience
    compact = " ".join(stems)[:600]
    for i in range(max(0, len(compact) - 3)):
        _hash_feature(f"c4:{compact[i : i + 4]}", 0.25, vec)

    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0.0:
        vec[0] = 1.0
        return vec
    return [x / norm for x in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    return float(sum(x * y for x, y in zip(a, b, strict=False)))


def vec_to_pg(vec: list[float]) -> str:
    """Convert `list[float]` -> Postgres vector literal `'[1.000000,2.000000,...]'`."""
    return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"


def intent_text(findings: list[dict], plan_summary: str) -> str:
    """Build a compact intent string from PR findings for semantic embedding."""
    parts = [plan_summary[:400]]
    for f in findings[:5]:
        parts.append(f"{f.get('severity', '')} {f.get('resource', '')} {f.get('message', '')}")
    return " ".join(parts)

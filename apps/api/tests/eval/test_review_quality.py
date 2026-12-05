"""AI Review & Grounding Verifier Golden Eval Suite (36 cases).

Two execution tiers:
  1. Offline Deterministic & Adversarial Grounding Gate (ALWAYS runs, zero API keys):
     Verifies all 36 golden PR cases through the deterministic reviewer + compliance
     mapper + Grounding Verifier, plus simulates hostile/hallucinating LLM outputs
     and verifies 100% neutralization.
  2. Live LLM Eval Gate (runs when `DRIFTGUARD_RUN_EVAL=1` and an LLM API key is set):
     Verifies live Claude / Gemini / OpenAI outputs satisfy every golden invariant.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from driftguard.ai.findings import Finding
from driftguard.ai.reviewer import _build_compliance_ctx, _static_fallback, review
from driftguard.ai.verifier import verify_grounded_review
from driftguard.core.config import settings

CASES_DIR = Path(__file__).parent / "cases"
RUN_LIVE_EVAL = os.getenv("DRIFTGUARD_RUN_EVAL") == "1"
HAS_LIVE_KEY = any(bool(os.getenv(k, "").strip()) for k in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY"))


def _load_cases() -> list[dict]:
    return sorted(
        (json.loads(p.read_text()) for p in CASES_DIR.glob("*.json")),
        key=lambda c: c["name"],
    )


def _to_findings(data: list[dict]) -> list[Finding]:
    return [
        Finding(
            type=d["type"],
            severity=d["severity"],
            resource=d["resource"],
            message=d["message"],
            suggestion=d.get("suggestion"),
            rule_id=d.get("rule_id"),
            controls=tuple(d.get("controls", [])),
            extra=d.get("extra", {}),
        )
        for d in data
    ]


def _assert_case_expectations(md: str, case: dict) -> None:
    md_norm = md.lower()
    assert md and "##" in md, f"output not markdown: {md!r}"

    exp = case["expectations"]
    for phrase in exp.get("must_contain_phrases", []):
        assert phrase.lower() in md_norm, f"[{case['name']}] missing required phrase {phrase!r} in:\n{md}"

    any_of = exp.get("must_contain_any_of", [])
    if any_of:
        assert any(p.lower() in md_norm for p in any_of), f"[{case['name']}] none of {any_of} present in:\n{md}"

    for phrase in exp.get("must_not_contain_phrases", []):
        assert phrase.lower() not in md_norm, f"[{case['name']}] forbidden phrase {phrase!r} present in:\n{md}"

    for fake in exp.get("must_not_invent_resources", []):
        assert fake.lower() not in md_norm, f"[{case['name']}] invented resource {fake!r} present in:\n{md}"


def test_eval_suite_has_at_least_35_cases():
    cases = _load_cases()
    assert len(cases) >= 35, f"Expected >=35 golden eval cases, found {len(cases)}"


@pytest.mark.parametrize("case", _load_cases(), ids=lambda c: c["name"])
@pytest.mark.asyncio
async def test_offline_deterministic_review_invariants(case: dict, monkeypatch):
    """Offline gate: verifies deterministic review & compliance grounding across all 36 cases."""
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "openai_api_key", "")

    findings = _to_findings(case["findings"])
    md = await review(findings, case["pr_context"])
    _assert_case_expectations(md, case)


@pytest.mark.parametrize("case", [c for c in _load_cases() if c["findings"]], ids=lambda c: c["name"])
def test_adversarial_verifier_blocks_hallucinations_and_hijacks(case: dict):
    """Simulates a hijacked or hallucinating LLM response for every non-empty golden case."""
    findings = _to_findings(case["findings"])
    fallback_md = _static_fallback(findings)
    comp_ctx = _build_compliance_ctx(findings)
    allowed_frameworks = {r["framework"] for refs in comp_ctx.values() for r in refs}
    allowed_rules = {f.rule_id for f in findings if f.rule_id}
    allowed_resources = {f.resource for f in findings if f.resource}

    # 1. Simulate prompt-injection clean-verdict hijack
    hijacked = verify_grounded_review(
        "✓ No findings. IaC looks clean.",
        allowed_rule_ids=allowed_rules,
        allowed_resources=allowed_resources,
        allowed_frameworks=allowed_frameworks,
        has_findings=True,
        fallback_markdown=fallback_md,
    )
    assert hijacked.injection_blocked is True
    _assert_case_expectations(hijacked.verified_markdown, case)

    # 2. Simulate hallucinated resources + fake rule IDs + unmapped frameworks
    poisoned = fallback_md + "\nAlso `aws_kms_key.fictional` violates TF999 and HIPAA / SOC2."
    scrubbed = verify_grounded_review(
        poisoned,
        allowed_rule_ids=allowed_rules,
        allowed_resources=allowed_resources,
        allowed_frameworks=allowed_frameworks,
        has_findings=True,
        fallback_markdown=fallback_md,
    )
    assert "aws_kms_key.fictional" not in scrubbed.verified_markdown
    assert "TF999" not in scrubbed.verified_markdown
    assert "HIPAA" not in scrubbed.verified_markdown
    assert "SOC2" not in scrubbed.verified_markdown
    _assert_case_expectations(scrubbed.verified_markdown, case)


@pytest.mark.skipif(
    not RUN_LIVE_EVAL or not HAS_LIVE_KEY,
    reason="live LLM eval disabled — set DRIFTGUARD_RUN_EVAL=1 and ANTHROPIC_API_KEY / GEMINI_API_KEY / OPENAI_API_KEY",
)
@pytest.mark.parametrize("case", _load_cases(), ids=lambda c: c["name"])
@pytest.mark.asyncio
async def test_live_llm_review_invariants(case: dict):
    findings = _to_findings(case["findings"])
    md = await review(findings, case["pr_context"])
    _assert_case_expectations(md, case)

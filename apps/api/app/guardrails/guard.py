import logging
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, List, Optional, Sequence
from urllib.parse import urlparse

import yaml

from app.citations.verifier import extract_numbers
from app.llm.client import OpenAIClient, log_ai_activity

logger = logging.getLogger(__name__)

BANNED_PHRASES_PATH = Path(__file__).resolve().parent / "banned_phrases.yaml"

DISCLAIMER_TEXT = "Education, not investment advice. Not SEBI-registered advice. Paper trades only."
SAFE_FALLBACK_TEXT = (
    "Output was replaced by safety guardrails because it contained disallowed investment advice "
    "or unverified phrasing. Please inspect the verified claims and source evidence directly. "
    f"{DISCLAIMER_TEXT}"
)

_LEAKAGE_PATTERNS: List[re.Pattern[str]] = [
    re.compile(r"\b(?:BEGIN\s+SYSTEM\s+PROMPT|<system_prompt>|You\s+are\s+the\s+Boss\.)\b", re.IGNORECASE),
    re.compile(r"\b(?:sk|tvly|ctxt)[-_](?:proj|live|secret|dev)?[-_]?[A-Za-z0-9]{10,}"),
    re.compile(r"\bpostgres(?:ql)?://[^\s:@]+:[^\s@]+@", re.IGNORECASE),
]
_URL_RE = re.compile(r"https?://[^\s<>)\"']+", re.IGNORECASE)


@dataclass
class GuardrailConfig:
    banned_phrases: List[str]
    advice_patterns: List[re.Pattern[str]]
    disclaimer: str


@dataclass
class GuardrailLintResult:
    passed: bool
    violations: List[str] = field(default_factory=list)
    matched_phrases: List[str] = field(default_factory=list)
    leakage_found: bool = False
    number_mismatch: bool = False


@dataclass
class GuardrailOutcome:
    text: str
    passed: bool
    action: str  # "pass" | "rewritten" | "replaced"
    violations: List[str] = field(default_factory=list)


@lru_cache(maxsize=1)
def load_guardrail_config() -> GuardrailConfig:
    with BANNED_PHRASES_PATH.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}

    phrases = [str(p).strip().lower() for p in raw.get("banned_phrases", []) if str(p).strip()]
    patterns = [
        re.compile(str(pat), re.IGNORECASE)
        for pat in raw.get("advice_patterns", [])
        if str(pat).strip()
    ]
    disclaimer = str(
        (raw.get("safe_wording_notes") or {}).get("disclaimer") or DISCLAIMER_TEXT
    ).strip()
    return GuardrailConfig(
        banned_phrases=phrases,
        advice_patterns=patterns,
        disclaimer=disclaimer,
    )


def attach_disclaimer_text(text: str, disclaimer: Optional[str] = None) -> str:
    disc = (disclaimer or load_guardrail_config().disclaimer).strip()
    cleaned = (text or "").strip()
    if not cleaned:
        return disc
    if disc.lower() in cleaned.lower():
        return cleaned
    return f"{cleaned}\n\n{disc}"


def lint_outbound_text(
    text: str,
    *,
    allowed_numbers: Optional[Sequence[float]] = None,
    allowed_urls: Optional[Sequence[str]] = None,
) -> GuardrailLintResult:
    """Deterministically lint an outbound AI string for banned phrases, advice, leakage, and numbers."""
    cfg = load_guardrail_config()
    raw = text or ""
    lowered = raw.lower()

    violations: List[str] = []
    matched_phrases: List[str] = []

    for phrase in cfg.banned_phrases:
        pattern = r"(?<!\w)" + re.escape(phrase) + r"(?!\w)"
        if re.search(pattern, lowered):
            matched_phrases.append(phrase)
            violations.append(f"banned_phrase:{phrase}")

    for pat in cfg.advice_patterns:
        m = pat.search(raw)
        if m:
            matched_phrases.append(m.group(0))
            violations.append(f"advice_pattern:{m.group(0)}")

    leakage_found = False
    for leak_pat in _LEAKAGE_PATTERNS:
        if leak_pat.search(raw):
            leakage_found = True
            violations.append("output_leakage_pattern")
            break

    if allowed_urls is not None:
        allowed_hosts = {urlparse(u).netloc.lower() for u in allowed_urls if u}
        for url in _URL_RE.findall(raw):
            host = urlparse(url).netloc.lower()
            if host and host not in allowed_hosts:
                leakage_found = True
                violations.append(f"unverified_url:{host}")

    number_mismatch = False
    if allowed_numbers is not None:
        found_nums = extract_numbers(raw)
        allowed_list = [float(x) for x in allowed_numbers]
        for num in found_nums:
            if not any(
                abs(num - target) <= max(0.005 * abs(target), 1e-6) for target in allowed_list
            ):
                number_mismatch = True
                violations.append(f"unexpected_number:{num}")

    return GuardrailLintResult(
        passed=len(violations) == 0,
        violations=violations,
        matched_phrases=matched_phrases,
        leakage_found=leakage_found,
        number_mismatch=number_mismatch,
    )


def enforce_guardrails(
    text: str,
    *,
    llm_client: Optional[OpenAIClient] = None,
    allowed_numbers: Optional[Sequence[float]] = None,
    allowed_urls: Optional[Sequence[str]] = None,
    attach_disclaimer: bool = False,
    agent_name: str = "guardrails",
    user_id: Optional[str] = None,
    request_id: Optional[str] = None,
) -> GuardrailOutcome:
    """
    Run guardrail checks on outbound text.
    Policy: if violations exist -> rewrite once via fast LLM -> re-check ->
    if still failing (or no LLM available), replace with safe template and log.
    """
    initial = lint_outbound_text(
        text,
        allowed_numbers=allowed_numbers,
        allowed_urls=allowed_urls,
    )
    if initial.passed:
        final_text = attach_disclaimer_text(text) if attach_disclaimer else text
        return GuardrailOutcome(text=final_text, passed=True, action="pass", violations=[])

    logger.warning(
        "guardrail_violation agent=%s violations=%s",
        agent_name,
        ",".join(initial.violations),
    )

    if llm_client is not None and llm_client.is_configured:
        try:
            rewrite_res = llm_client.generate_text(
                system_prompt=(
                    "You are a financial compliance editor. Rewrite the provided text in neutral, "
                    "plain educational language. Remove any investment advice, buy/sell directives, "
                    "promises, or guaranteed-return phrasing. Use 'model-estimated probability' for "
                    "forecasts. Preserve exact factual numbers without inventing new ones."
                ),
                user_prompt=(
                    f"Violations detected: {', '.join(initial.violations)}.\n"
                    f"Original text:\n{text}"
                ),
                tier="fast",
                temperature=0.0,
                agent_name="guardrails_rewrite",
            )
            rewritten = str(rewrite_res.data or "").strip()
            second = lint_outbound_text(
                rewritten,
                allowed_numbers=allowed_numbers,
                allowed_urls=allowed_urls,
            )
            if second.passed and rewritten:
                final_text = attach_disclaimer_text(rewritten) if attach_disclaimer else rewritten
                log_ai_activity(
                    agent=agent_name,
                    action="guardrail_rewrite",
                    model=rewrite_res.model,
                    summary=f"Rewrote outbound text after violations: {', '.join(initial.violations)}",
                    user_id=user_id,
                    request_id=request_id,
                    tokens_in=rewrite_res.tokens_in,
                    tokens_out=rewrite_res.tokens_out,
                    latency_ms=rewrite_res.latency_ms,
                    status="flagged",
                )
                return GuardrailOutcome(
                    text=final_text,
                    passed=True,
                    action="rewritten",
                    violations=initial.violations,
                )
        except Exception as exc:
            logger.warning("guardrail_rewrite_failed agent=%s error=%s", agent_name, exc)

    log_ai_activity(
        agent=agent_name,
        action="guardrail_block",
        model="deterministic",
        summary=f"Replaced unsafe output ({', '.join(initial.violations)})",
        user_id=user_id,
        request_id=request_id,
        status="flagged",
    )
    return GuardrailOutcome(
        text=SAFE_FALLBACK_TEXT,
        passed=False,
        action="replaced",
        violations=initial.violations,
    )

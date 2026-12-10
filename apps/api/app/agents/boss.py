import logging
import uuid
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

from app.agents.research import BlockedSpanNotice, ResearchAgent, ResearchGatherOutput
from app.agents.schemas import (
    ClaimPublic,
    EvidencePublic,
    FinancialStatementRow,
    ReportBullet,
    ResearchReportResponse,
    ResearchReportSections,
)
from app.agents.store import research_store
from app.citations.verifier import ClaimItem, EvidenceItem, VerificationResult
from app.config.settings import Settings, get_settings
from app.guardrails.guard import enforce_guardrails
from app.llm.client import OpenAIClient, get_openai_client, log_ai_activity

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str, Dict[str, object]], None]


class BossAgent:
    """Orchestrates Research Agent, Shield, Citation Verifier, report synthesis, and Guardrails."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm_client: Optional[OpenAIClient] = None,
        research_agent: Optional[ResearchAgent] = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._llm = llm_client or get_openai_client(self._settings)
        self._research = research_agent or ResearchAgent(self._settings, self._llm)

    def _synthesize_sections_llm(
        self,
        ticker: str,
        company_name: str,
        verified_claims: List[ClaimItem],
        user_id: Optional[str],
        request_id: Optional[str],
    ) -> Optional[ResearchReportSections]:
        if not self._llm.is_configured or not verified_claims:
            return None

        claims_block = "\n".join(
            f"- id={c.id} | type={c.type} | text={c.text}" for c in verified_claims
        )
        system_prompt = (
            "You are the Boss Agent of an Indian equity research desk. "
            "Write a plain-language research report ONLY from the VERIFIED claims provided. "
            "Cite exact claim ids in each bullet's claim_ids array. "
            "Never invent numbers or facts, give no buy/sell advice, and use 'model-estimated' "
            "for any forward-looking statements. If evidence for a section is absent, return an "
            "empty list for that section. "
            "Return JSON matching keys: overview, financials, strengths, weaknesses, opportunities, risks, "
            "where each value is a list of {\"text\": \"...\", \"claim_ids\": [\"...\"]}."
        )
        user_prompt = (
            f"Company: {company_name} ({ticker})\n"
            f"VERIFIED CLAIMS:\n{claims_block}"
        )
        try:
            res = self._llm.generate_structured(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_model=ResearchReportSections,
                tier="strong",
                temperature=0.1,
                agent_name="boss",
                action_name="write_report",
            )
            log_ai_activity(
                agent="boss",
                action="write_report",
                model=res.model,
                summary=f"Compiled verified report for {ticker}",
                user_id=user_id,
                request_id=request_id,
                tokens_in=res.tokens_in,
                tokens_out=res.tokens_out,
                latency_ms=res.latency_ms,
                cache_hit=res.cache_hit,
            )
            return res.data
        except Exception as exc:
            logger.warning("BossAgent LLM report synthesis failed, using fallback: %s", exc)
            return None

    def _fallback_sections(
        self,
        company_name: str,
        ticker: str,
        verified_claims: List[ClaimItem],
    ) -> ResearchReportSections:
        fact_claims = [c for c in verified_claims if c.type == "fact"]
        computed_claims = [c for c in verified_claims if c.type == "computed"]
        inference_claims = [c for c in verified_claims if c.type == "inference"]

        overview = (
            [ReportBullet(text=fact_claims[0].text, claim_ids=[fact_claims[0].id])]
            if fact_claims
            else [ReportBullet(text=f"{company_name} ({ticker}) overview not available from verified sources.", claim_ids=[])]
        )
        financials = [ReportBullet(text=c.text, claim_ids=[c.id]) for c in computed_claims]
        if not financials and len(fact_claims) > 1:
            financials = [ReportBullet(text=fact_claims[1].text, claim_ids=[fact_claims[1].id])]

        strengths = [
            ReportBullet(text=c.text, claim_ids=[c.id])
            for c in fact_claims[1:3]
        ]
        opportunities = [
            ReportBullet(
                text=c.text if "ai inference" in c.text.lower() else f"{c.text} (AI inference)",
                claim_ids=[c.id],
            )
            for c in inference_claims
        ]
        if not opportunities and len(fact_claims) > 3:
            opportunities = [ReportBullet(text=fact_claims[3].text, claim_ids=[fact_claims[3].id])]

        weaknesses: List[ReportBullet] = []
        if len(fact_claims) > 3:
            weaknesses = [
                ReportBullet(text=c.text, claim_ids=[c.id])
                for c in fact_claims[3:4]
            ]
        elif computed_claims:
            weaknesses = [
                ReportBullet(
                    text=f"Near-term performance sensitivity should be monitored against the recent move ({computed_claims[0].text})",
                    claim_ids=[computed_claims[0].id],
                )
            ]

        risks: List[ReportBullet] = (
            [
                ReportBullet(
                    text="Equity prices remain subject to market volatility and sector cycle shifts.",
                    claim_ids=[verified_claims[0].id],
                )
            ]
            if verified_claims
            else []
        )

        return ResearchReportSections(
            overview=overview,
            financials=financials,
            strengths=strengths,
            weaknesses=weaknesses,
            opportunities=opportunities,
            risks=risks,
        )

    def _sanitize_sections(
        self,
        sections: ResearchReportSections,
        verified_map: Dict[str, ClaimItem],
        allowed_urls: List[str],
        user_id: Optional[str],
        request_id: Optional[str],
    ) -> ResearchReportSections:
        """Ensure bullets cite ONLY verified claims and pass Guardrail post-processing."""
        clean_dict: Dict[str, List[ReportBullet]] = {}
        for section_name in ("overview", "financials", "strengths", "weaknesses", "opportunities", "risks"):
            raw_bullets: List[ReportBullet] = getattr(sections, section_name)
            cleaned_bullets: List[ReportBullet] = []
            for bullet in raw_bullets:
                valid_ids = [cid for cid in bullet.claim_ids if cid in verified_map]
                if not valid_ids and bullet.claim_ids:
                    # Drop bullets that only cited unverified/non-existent claims
                    continue
                guarded = enforce_guardrails(
                    bullet.text,
                    llm_client=self._llm if self._llm.is_configured else None,
                    allowed_urls=allowed_urls,
                    attach_disclaimer=False,
                    agent_name="boss",
                    user_id=user_id,
                    request_id=request_id,
                )
                cleaned_bullets.append(ReportBullet(text=guarded.text, claim_ids=valid_ids))
            clean_dict[section_name] = cleaned_bullets
        return ResearchReportSections(**clean_dict)

    def run_research(
        self,
        ticker_or_alias: str,
        *,
        user_id: str,
        request_id: Optional[str] = None,
        emit: Optional[ProgressCallback] = None,
    ) -> ResearchReportResponse:
        """Execute full Phase 1 research pipeline and persist verified report."""

        def _emit(event: str, data: Dict[str, object]) -> None:
            if emit is not None:
                emit(event, data)

        _emit("progress", {"step": "plan", "label": "Boss Agent planning research workflow", "pct": 10})
        _emit("progress", {"step": "gather", "label": "Gathering NSE quotes, filings & news", "pct": 30})

        gather: ResearchGatherOutput = self._research.gather_documents(ticker_or_alias)

        for b in gather.blocked:
            research_store.save_flagged_item(
                user_id=user_id,
                kind="prompt_injection",
                source=b.source,
                removed_text=b.removed_text,
                reason=b.reason,
                severity="high",
            )
            _emit("blocked", {"item": b.item, "reason": b.reason})

        _emit("progress", {"step": "extract", "label": "Extracting claims & verifying citations", "pct": 60})
        verification: VerificationResult
        evidence_items: List[EvidenceItem]
        verification, evidence_items = self._research.extract_and_verify(
            gather,
            user_id=user_id,
            request_id=request_id,
        )

        public_claims: List[ClaimPublic] = []
        for clm in verification.claims:
            pub = ClaimPublic(
                id=clm.id,
                type=clm.type,
                text=clm.text,
                evidence_ids=clm.evidence_ids,
                status=clm.status,
                formula=clm.formula,
                supports=clm.supports,
            )
            public_claims.append(pub)
            _emit("claim", {"claim": pub.model_dump()})

        verified_claims = [c for c in verification.claims if c.status == "verified"]
        verified_map = {c.id: c for c in verified_claims}

        _emit("progress", {"step": "synthesize", "label": "Boss Agent compiling verified report", "pct": 85})
        raw_sections = self._synthesize_sections_llm(
            gather.ticker,
            gather.company_name,
            verified_claims,
            user_id=user_id,
            request_id=request_id,
        )
        if raw_sections is None:
            raw_sections = self._fallback_sections(gather.company_name, gather.ticker, verified_claims)

        allowed_urls = [ev.url for ev in evidence_items if ev.url]
        safe_sections = self._sanitize_sections(
            raw_sections,
            verified_map,
            allowed_urls=allowed_urls,
            user_id=user_id,
            request_id=request_id,
        )

        report = ResearchReportResponse(
            id=str(uuid.uuid4()),
            ticker=gather.ticker,
            company_name=gather.company_name,
            citation_score=verification.citation_score,
            total_claims=verification.total_claims,
            verified_claims=verification.verified_claims,
            created_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            sections=safe_sections,
            claims=public_claims,
            evidence=[
                EvidencePublic(
                    id=ev.id,
                    source_type=ev.source_type,
                    title=ev.title,
                    url=ev.url,
                    retrieved_at=ev.retrieved_at,
                    page=ev.page,
                    passage=ev.passage,
                )
                for ev in evidence_items
            ],
            statements=[
                FinancialStatementRow(**row)
                for row in (getattr(gather, "statements", None) or [])
            ],
        )

        research_store.save_report(
            user_id=user_id,
            report=report,
            claims=verification.claims,
            evidence=evidence_items,
        )

        log_ai_activity(
            agent="boss",
            action="research_report",
            model=self._llm.resolve_model("strong") if self._llm.is_configured else "deterministic",
            summary=f"Compiled report for {report.ticker} ({report.citation_score}% citation score)",
            user_id=user_id,
            request_id=request_id,
            status="ok",
        )

        _emit("progress", {"step": "complete", "label": "Verified research report ready", "pct": 100})
        _emit(
            "done",
            {
                "report_id": report.id,
                "citation_score": report.citation_score,
                "report": report.model_dump(),
            },
        )
        return report

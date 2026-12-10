import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Callable, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field

from app.agents.research import ResearchAgent
from app.agents.schemas import ClaimPublic, EvidencePublic
from app.agents.store import research_store
from app.citations.verifier import ClaimItem, EvidenceItem, verify_claims
from app.config.settings import Settings, get_settings
from app.db.client import get_supabase_client
from app.guardrails.guard import enforce_guardrails
from app.llm.client import OpenAIClient, get_openai_client, log_ai_activity
from app.market.adapters import get_indices
from app.market.nifty50 import normalize_ticker
from app.shield.pipeline import ShieldPipeline

logger = logging.getLogger(__name__)

DebateMode = Literal["thesis", "claim_check"]
AgentSide = Literal["bull", "bear", "neutral"]


class DebateMessageModel(BaseModel):
    id: str
    agent: AgentSide
    round: int
    text: str
    claims: List[ClaimPublic] = Field(default_factory=list)
    verified_ratio: float = 1.0
    flagged: bool = False
    created_at: str


class DebateVerdictModel(BaseModel):
    stance: Literal["favourable", "unfavourable", "mixed"]
    probability: float = Field(ge=0.05, le=0.95)
    for_claims: List[str] = Field(default_factory=list, alias="for")
    against: List[str] = Field(default_factory=list)
    change_my_mind: List[str] = Field(default_factory=list)
    rationale: Optional[str] = None

    model_config = {"populate_by_name": True}


class DebateRecordModel(BaseModel):
    id: str
    ticker: str
    mode: DebateMode
    claim_text: Optional[str] = None
    messages: List[DebateMessageModel] = Field(default_factory=list)
    verdict: Optional[DebateVerdictModel] = None
    evidence: List[EvidencePublic] = Field(default_factory=list)
    platforms_checked: List[str] = Field(default_factory=list)
    created_at: str


class _LLMDebateClaimRef(BaseModel):
    claim_id: Optional[str] = None
    type: Literal["fact", "computed", "inference"] = "fact"
    text: str
    evidence_ids: List[str] = Field(default_factory=list)
    supports: List[str] = Field(default_factory=list)


class _LLMDebateTurnOut(BaseModel):
    text: str
    claims: List[_LLMDebateClaimRef] = Field(default_factory=list)


class _LLMJudgeOut(BaseModel):
    stance: Literal["favourable", "unfavourable", "mixed"]
    probability: float = Field(ge=0.05, le=0.95)
    for_ids: List[str] = Field(default_factory=list)
    against_ids: List[str] = Field(default_factory=list)
    change_my_mind: List[str] = Field(default_factory=list)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class DebateStore:
    """Stores debates, messages, and verdicts in memory + Supabase."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._debates: Dict[str, Tuple[str, DebateRecordModel]] = {}

    def create(
        self,
        *,
        user_id: str,
        ticker: str,
        mode: DebateMode,
        claim_text: Optional[str] = None,
    ) -> DebateRecordModel:
        rec = DebateRecordModel(
            id=str(uuid.uuid4()),
            ticker=normalize_ticker(ticker),
            mode=mode,
            claim_text=claim_text.strip() if claim_text else None,
            messages=[],
            verdict=None,
            created_at=_now_iso(),
        )
        with self._lock:
            self._debates[rec.id] = (user_id, rec)

        client = get_supabase_client()
        if client is not None:
            try:
                client.table("debates").insert(
                    {
                        "id": rec.id,
                        "user_id": user_id,
                        "ticker": rec.ticker,
                        "mode": rec.mode,
                        "claim_text": rec.claim_text,
                        "verdict": None,
                        "created_at": rec.created_at,
                    }
                ).execute()
            except Exception as exc:
                logger.debug("Supabase debates insert skipped: %s", exc)
        return rec

    def get(self, debate_id: str, user_id: str) -> Optional[DebateRecordModel]:
        with self._lock:
            entry = self._debates.get(debate_id)
            if entry and entry[0] == user_id:
                return entry[1]

        client = get_supabase_client()
        if client is None:
            return None
        try:
            res = (
                client.table("debates")
                .select("*")
                .eq("id", debate_id)
                .eq("user_id", user_id)
                .limit(1)
                .execute()
            )
            if not res.data:
                return None
            row = res.data[0]
            msg_res = (
                client.table("debate_messages")
                .select("*")
                .eq("debate_id", debate_id)
                .eq("user_id", user_id)
                .order("round")
                .execute()
            )
            clm_res = (
                client.table("claims")
                .select("*")
                .eq("debate_id", debate_id)
                .eq("user_id", user_id)
                .execute()
            )
            claims_by_id = {
                c["id"]: ClaimPublic(
                    id=c["id"],
                    type=c["type"],
                    text=c["text"],
                    evidence_ids=c.get("evidence_ids") or [],
                    status=c["status"],
                    formula=c.get("formula"),
                    supports=c.get("supports") or [],
                )
                for c in (clm_res.data or [])
            }
            messages: List[DebateMessageModel] = []
            for m in msg_res.data or []:
                if m.get("agent") == "judge":
                    continue
                cids = m.get("claim_ids") or []
                vr = float(m.get("verified_ratio") if m.get("verified_ratio") is not None else 1.0)
                messages.append(
                    DebateMessageModel(
                        id=str(m["id"]),
                        agent=m["agent"],
                        round=int(m["round"]),
                        text=m["text"],
                        claims=[claims_by_id[cid] for cid in cids if cid in claims_by_id],
                        verified_ratio=vr,
                        flagged=vr < 1.0,
                        created_at=str(m.get("created_at") or ""),
                    )
                )
            verdict = DebateVerdictModel(**row["verdict"]) if row.get("verdict") else None
            rec = DebateRecordModel(
                id=str(row["id"]),
                ticker=row.get("ticker") or "",
                mode=row.get("mode") or "thesis",
                claim_text=row.get("claim_text"),
                messages=messages,
                verdict=verdict,
                created_at=str(row.get("created_at") or ""),
            )
            with self._lock:
                self._debates[rec.id] = (user_id, rec)
            return rec
        except Exception as exc:
            logger.debug("Supabase get debate skipped: %s", exc)
            return None

    def save_completed(
        self,
        *,
        user_id: str,
        debate: DebateRecordModel,
        all_claims: List[ClaimItem],
        evidence: List[EvidenceItem],
    ) -> None:
        with self._lock:
            self._debates[debate.id] = (user_id, debate)

        client = get_supabase_client()
        if client is None:
            return
        try:
            verdict_dict = (
                debate.verdict.model_dump(by_alias=True) if debate.verdict is not None else None
            )
            client.table("debates").update({"verdict": verdict_dict}).eq("id", debate.id).eq(
                "user_id", user_id
            ).execute()

            if evidence:
                client.table("evidence").upsert(
                    [
                        {
                            "id": ev.id,
                            "user_id": user_id,
                            "source_type": ev.source_type,
                            "title": ev.title,
                            "url": ev.url,
                            "retrieved_at": ev.retrieved_at,
                            "page": ev.page,
                            "passage": ev.passage[:300],
                            "source_text": ev.source_text or ev.passage,
                        }
                        for ev in evidence
                    ]
                ).execute()

            if all_claims:
                client.table("claims").upsert(
                    [
                        {
                            "id": c.id,
                            "user_id": user_id,
                            "debate_id": debate.id,
                            "type": c.type,
                            "text": c.text,
                            "evidence_ids": c.evidence_ids,
                            "formula": c.formula,
                            "supports": c.supports,
                            "status": c.status,
                        }
                        for c in all_claims
                    ]
                ).execute()

            if debate.messages:
                client.table("debate_messages").upsert(
                    [
                        {
                            "id": m.id,
                            "debate_id": debate.id,
                            "user_id": user_id,
                            "agent": m.agent,
                            "round": m.round,
                            "text": m.text,
                            "claim_ids": [c.id for c in m.claims],
                            "verified_ratio": m.verified_ratio,
                            "created_at": m.created_at,
                        }
                        for m in debate.messages
                    ]
                ).execute()
        except Exception as exc:
            logger.debug("Supabase debate persistence skipped: %s", exc)

    def list_debates(self, user_id: str, limit: int = 25) -> List[DebateRecordModel]:
        by_id: Dict[str, DebateRecordModel] = {}
        with self._lock:
            for did, (owner, rec) in self._debates.items():
                if owner == user_id:
                    by_id[did] = rec

        client = get_supabase_client()
        if client is not None:
            try:
                res = (
                    client.table("debates")
                    .select("id")
                    .eq("user_id", user_id)
                    .order("created_at", desc=True)
                    .limit(limit)
                    .execute()
                )
                for row in res.data or []:
                    did = str(row["id"])
                    if did not in by_id:
                        loaded = self.get(did, user_id)
                        if loaded is not None:
                            by_id[did] = loaded
            except Exception as exc:
                logger.debug("Supabase list_debates skipped: %s", exc)

        return sorted(by_id.values(), key=lambda d: d.created_at, reverse=True)[:limit]


debate_store = DebateStore()


class DebateOrchestrator:
    """Runs 2-round Bull/Bear/Neutral debate with per-message verification + Judge verdict."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm_client: Optional[OpenAIClient] = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._llm = llm_client or get_openai_client(self._settings)

    def _prepare_evidence(
        self,
        debate: DebateRecordModel,
        user_id: str,
    ) -> Tuple[List[ClaimItem], List[EvidenceItem], str, List[str]]:
        platforms_checked: List[str] = []

        if debate.mode == "claim_check" and debate.claim_text:
            shield = ShieldPipeline(settings=self._settings, llm_client=self._llm)
            sh_res = shield.analyze(
                text=debate.claim_text,
                source_label="Debate claim check",
                user_id=user_id,
            )
            platforms_checked = [
                "Google News RSS",
                "Bing News RSS",
                "NSE/BSE/SEBI Trusted Domains",
            ]
            if self._settings.tavily_keys:
                platforms_checked.insert(0, "Tavily")

            ev_items: List[EvidenceItem] = []
            claims: List[ClaimItem] = []
            now = _now_iso()
            for a in sh_res.claims:
                if a.sources:
                    for s in a.sources[:3]:
                        ev_id = str(uuid.uuid4())
                        passage = f"Trusted source ({s.domain}): {s.title}. Claim '{a.text[:100]}' assessment: {a.verdict} (credibility {a.credibility}/100)."[:300]
                        ev_items.append(
                            EvidenceItem(
                                id=ev_id,
                                source_type="news",
                                title=s.title,
                                url=s.url,
                                retrieved_at=now,
                                page=None,
                                passage=passage,
                                source_text=passage,
                            )
                        )
                        claims.append(
                            ClaimItem(
                                id=str(uuid.uuid4()),
                                type="fact",
                                text=passage,
                                evidence_ids=[ev_id],
                            )
                        )
                else:
                    ev_id = str(uuid.uuid4())
                    passage = (
                        f"Cross-check on '{a.text[:120]}' across {', '.join(platforms_checked)} found 0 corroborating trusted sources "
                        f"(credibility {a.credibility}/100, verdict: {a.verdict})."
                    )[:300]
                    ev_items.append(
                        EvidenceItem(
                            id=ev_id,
                            source_type="web",
                            title="Multi-Platform Trusted-Domain Cross-Check",
                            url="https://www.sebi.gov.in/",
                            retrieved_at=now,
                            page=None,
                            passage=passage,
                            source_text=passage,
                        )
                    )
                    claims.append(
                        ClaimItem(
                            id=str(uuid.uuid4()),
                            type="fact",
                            text=passage,
                            evidence_ids=[ev_id],
                        )
                    )
            ver = verify_claims(claims, ev_items)
            return ver.claims, ev_items, sh_res.summary, platforms_checked

        # Thesis mode: gather fresh live evidence across Yahoo Finance, Google News, Bing News, & Tavily
        platforms_checked = ["Yahoo Finance (NSE)", "Google News RSS", "Bing News RSS"]
        if self._settings.tavily_keys:
            platforms_checked.insert(0, "Tavily")

        try:
            ra = ResearchAgent(settings=self._settings, llm_client=self._llm)
            gather = ra.gather_documents(debate.ticker)
            ver, ev_items = ra.extract_and_verify(gather, user_id=user_id)
            verified = [c for c in ver.claims if c.status == "verified"]

            # Enrich with live benchmark index context & crowd sentiment derived from cross-checked headlines
            extra_claims: List[ClaimItem] = []
            try:
                idx_res = get_indices()
                if idx_res.indices:
                    nifty = idx_res.indices[0]
                    bench_text = (
                        f"Benchmark {nifty.name} is at {nifty.value:,.2f} ({nifty.change_pct:+.2f}% on the session), "
                        f"setting broader market context for {gather.company_name} ({gather.sector})."
                    )
                    bench_ev = EvidenceItem(
                        id=str(uuid.uuid4()),
                        source_type="price_data",
                        title=f"NSE Benchmark Snapshot ({idx_res.meta.source})",
                        url="https://www.nseindia.com/",
                        retrieved_at=_now_iso(),
                        page=1,
                        passage=bench_text[:300],
                        source_text=bench_text,
                    )
                    ev_items.append(bench_ev)
                    extra_claims.append(
                        ClaimItem(
                            id=str(uuid.uuid4()),
                            type="fact",
                            text=bench_text,
                            evidence_ids=[bench_ev.id],
                        )
                    )
            except Exception:
                pass

            try:
                from app.agents.sentiment import SocialSentimentAgent

                headline_posts = [
                    f"{ev.title}. {ev.passage}"
                    for ev in ev_items
                    if ev.source_type in ("news", "web")
                ]
                if headline_posts:
                    sent = SocialSentimentAgent(settings=self._settings, llm_client=self._llm).analyze(
                        debate.ticker,
                        posts=headline_posts,
                    )
                    sent_text = (
                        f"Cross-platform news mood for {gather.company_name} scores {sent.label} "
                        f"({sent.mood:+.2f} across {sent.sample_size} live press items; crowd mood is not fact)."
                    )
                    sent_ev = EvidenceItem(
                        id=str(uuid.uuid4()),
                        source_type="web",
                        title="Multi-Platform News Sentiment Aggregate",
                        url="https://news.google.com/",
                        retrieved_at=_now_iso(),
                        page=None,
                        passage=sent_text[:300],
                        source_text=sent_text,
                    )
                    ev_items.append(sent_ev)
                    extra_claims.append(
                        ClaimItem(
                            id=str(uuid.uuid4()),
                            type="fact",
                            text=sent_text,
                            evidence_ids=[sent_ev.id],
                        )
                    )
            except Exception:
                pass

            if extra_claims:
                extra_ver = verify_claims(extra_claims, ev_items)
                verified.extend([c for c in extra_ver.claims if c.status == "verified"])

            if verified:
                ret_3m = gather.metrics_snapshot.get("return_3m_pct")
                q_meta = gather.metrics_snapshot.get("quote") or {}
                fund_meta = gather.metrics_snapshot.get("fundamentals") or {}
                ctx_parts = [
                    f"Company: {gather.company_name} ({gather.ticker}, {gather.sector})",
                ]
                if q_meta.get("price") is not None:
                    ctx_parts.append(
                        f"Live price Rs {q_meta['price']:,.2f} ({q_meta.get('change_pct', 0.0):+.2f}%)"
                    )
                if ret_3m is not None:
                    ctx_parts.append(f"3M return {ret_3m:+.2f}%")
                if isinstance(fund_meta.get("trailing_pe"), (int, float)):
                    ctx_parts.append(f"P/E {fund_meta['trailing_pe']:.1f}x")
                if isinstance(fund_meta.get("return_on_equity"), (int, float)):
                    ctx_parts.append(f"ROE {fund_meta['return_on_equity'] * 100:.1f}%")
                ctx_parts.append(f"Sources: {len(ev_items)} live items across {', '.join(platforms_checked)}")
                return (
                    verified,
                    ev_items,
                    " | ".join(ctx_parts),
                    platforms_checked,
                )
        except Exception as exc:
            logger.warning("Live debate gather failed for %s, checking web/stored fallback: %s", debate.ticker, exc)

        # Fallback: direct live web cross-check for uncommon symbols before stored reports
        try:
            from app.agents.web_crosscheck import cross_check_web_sources

            clean_sym = debate.ticker.replace(".NS", "").replace(".BO", "")
            hits = cross_check_web_sources(
                f"{clean_sym} India NSE stock news fundamentals",
                ticker=debate.ticker,
                settings=self._settings,
                max_results=5,
            )
            if hits:
                now = _now_iso()
                ev_items_w: List[EvidenceItem] = []
                claims_w: List[ClaimItem] = []
                for h in hits[:4]:
                    ev_id = str(uuid.uuid4())
                    snippet = f"{h['title']}. {h.get('content', '')}".strip()[:280]
                    ev_items_w.append(
                        EvidenceItem(
                            id=ev_id,
                            source_type="news",
                            title=f"[{h.get('platform', 'Web')} · {h.get('publisher', 'News')}] {h['title']}",
                            url=h.get("article_url") or h["url"],
                            retrieved_at=now,
                            page=None,
                            passage=snippet,
                            source_text=snippet,
                        )
                    )
                    claims_w.append(
                        ClaimItem(
                            id=str(uuid.uuid4()),
                            type="fact",
                            text=snippet,
                            evidence_ids=[ev_id],
                        )
                    )
                ver_w = verify_claims(claims_w, ev_items_w)
                verified_w = [c for c in ver_w.claims if c.status == "verified"]
                if verified_w:
                    return (
                        verified_w,
                        ev_items_w,
                        f"Cross-checked {len(ev_items_w)} live web news items across {', '.join(platforms_checked)} for {debate.ticker}.",
                        platforms_checked,
                    )
        except Exception:
            pass

        # Fallback to stored report only if live gather yielded nothing
        summaries = research_store.list_reports(user_id=user_id, ticker=debate.ticker)
        if summaries:
            rep = research_store.get_report(summaries[0].id, user_id=user_id)
            if rep and rep.claims and rep.evidence:
                ev_items = [
                    EvidenceItem(
                        id=e.id,
                        source_type=e.source_type,
                        title=e.title,
                        url=e.url,
                        retrieved_at=e.retrieved_at,
                        page=e.page,
                        passage=e.passage,
                        source_text=e.passage,
                    )
                    for e in rep.evidence
                ]
                clm_items = [
                    ClaimItem(
                        id=c.id,
                        type=c.type,
                        text=c.text,
                        evidence_ids=c.evidence_ids,
                        status=c.status,
                        formula=c.formula,
                        supports=c.supports,
                    )
                    for c in rep.claims
                    if c.status == "verified"
                ]
                if clm_items:
                    return clm_items, ev_items, f"Loaded {len(clm_items)} verified claims for {debate.ticker}.", ["Stored Evidence Cache"]

        return [], [], f"No verified claims gathered for {debate.ticker}.", platforms_checked

    def _run_turn(
        self,
        *,
        agent: AgentSide,
        round_num: int,
        debate: DebateRecordModel,
        verified_pool: List[ClaimItem],
        evidence_pool: List[EvidenceItem],
        prior_messages: List[DebateMessageModel],
        context_note: str,
    ) -> Tuple[DebateMessageModel, List[ClaimItem]]:
        ev_map = {e.id: e for e in evidence_pool}
        pool_map = {c.id: c for c in verified_pool}
        opposing_claims = [
            c
            for m in prior_messages
            if m.agent != agent
            for c in m.claims
            if c.status == "verified"
        ]

        if self._llm.is_configured and verified_pool:
            try:
                claims_str = "\n".join(
                    f"- claim_id={c.id} | type={c.type} | evidence_ids={c.evidence_ids} | text={c.text}"
                    for c in verified_pool
                )
                prior_str = "\n".join(
                    f"[{m.agent.upper()} R{m.round}] {m.text}" for m in prior_messages
                ) or "None yet."
                rebuttal_req = (
                    f"This is Round 2 (rebuttal). You MUST explicitly reference and rebut at least one opposing claim ID from: "
                    f"{[c.id for c in opposing_claims[:4]]}."
                    if round_num == 2 and opposing_claims
                    else "This is Round 1 (opening statement)."
                )
                role_desc = {
                    "bull": "Constructive Bull analyst highlighting verified upside drivers and resilience.",
                    "bear": "Skeptical Bear analyst highlighting verified risks, headwinds, or valuation/credibility concerns.",
                    "neutral": "Balanced Neutral analyst weighing both sides and identifying missing evidence.",
                }[agent]
                res = self._llm.generate_structured(
                    system_prompt=(
                        f"You are the {agent.upper()} agent in a structured financial debate ({role_desc}). "
                        "Use ONLY the verified claims and evidence_ids provided. Never give buy/sell advice. "
                        f"{rebuttal_req} "
                        "Return JSON: {\"text\": \"2-3 concise sentences citing [claim_id]\", "
                        "\"claims\": [{\"claim_id\": \"existing id if reusing\", \"type\": \"fact|computed|inference\", "
                        "\"text\": \"...\", \"evidence_ids\": [\"...\"], \"supports\": [\"...\"]}]}."
                    ),
                    user_prompt=(
                        f"Ticker: {debate.ticker} | Mode: {debate.mode}\n"
                        f"Claim under review: {debate.claim_text or 'Company investment thesis'}\n"
                        f"Context: {context_note}\n"
                        f"Verified claims:\n{claims_str}\n\nPrior debate:\n{prior_str}"
                    ),
                    response_model=_LLMDebateTurnOut,
                    tier="fast",
                    temperature=0.1,
                    agent_name=agent,
                    action_name=f"debate_round_{round_num}",
                )

                turn_claims: List[ClaimItem] = []
                for ref in res.data.claims[:3]:
                    if ref.claim_id and ref.claim_id in pool_map:
                        base_c = pool_map[ref.claim_id]
                        turn_claims.append(base_c.model_copy(deep=True))
                    else:
                        valid_eids = [eid for eid in ref.evidence_ids if eid in ev_map]
                        turn_claims.append(
                            ClaimItem(
                                id=str(uuid.uuid4()),
                                type=ref.type,
                                text=ref.text,
                                evidence_ids=valid_eids,
                                supports=[sid for sid in ref.supports if sid in pool_map],
                            )
                        )
                if not turn_claims and verified_pool:
                    pick = verified_pool[0]
                    turn_claims = [pick.model_copy(deep=True)]

                # Per-message verification (docs/AGENTS.md line 64)
                ver = verify_claims(turn_claims, evidence_pool)
                verified_ratio = round(ver.verified_claims / max(1, ver.total_claims), 3)
                guarded = enforce_guardrails(
                    res.data.text,
                    llm_client=self._llm,
                    agent_name=agent,
                )
                pub_claims = [
                    ClaimPublic(
                        id=c.id,
                        type=c.type,
                        text=c.text,
                        evidence_ids=c.evidence_ids,
                        status=c.status,
                        formula=c.formula,
                        supports=c.supports,
                    )
                    for c in ver.claims
                ]
                msg = DebateMessageModel(
                    id=str(uuid.uuid4()),
                    agent=agent,
                    round=round_num,
                    text=guarded.text,
                    claims=pub_claims,
                    verified_ratio=verified_ratio,
                    flagged=verified_ratio < 1.0,
                    created_at=_now_iso(),
                )
                return msg, ver.claims
            except Exception as exc:
                logger.warning("Debate %s R%d LLM fallback: %s", agent, round_num, exc)

        # Structured multi-source real-data turn builder (assigns distinct claims/sources per agent & round)
        used_cids = {c.id for m in prior_messages for c in m.claims}
        bucket_quote: List[ClaimItem] = []
        bucket_fund: List[ClaimItem] = []
        bucket_news: List[ClaimItem] = []
        bucket_macro: List[ClaimItem] = []
        for c in verified_pool:
            ev = ev_map.get(c.evidence_ids[0]) if c.evidence_ids else None
            st = ev.source_type if ev else ""
            txt_l = c.text.lower()
            if "benchmark" in txt_l or "crowd mood" in txt_l or st == "web":
                bucket_macro.append(c)
            elif st == "price_data" or c.type == "computed":
                bucket_quote.append(c)
            elif st == "statement":
                bucket_fund.append(c)
            elif st == "news":
                bucket_news.append(c)
            else:
                bucket_macro.append(c)

        def _pick_distinct(candidates: List[ClaimItem], fallback_list: List[ClaimItem]) -> Optional[ClaimItem]:
            for item in candidates:
                if item.id not in used_cids:
                    used_cids.add(item.id)
                    return item.model_copy(deep=True)
            for item in fallback_list:
                if item.id not in used_cids:
                    used_cids.add(item.id)
                    return item.model_copy(deep=True)
            return candidates[0].model_copy(deep=True) if candidates else (
                fallback_list[0].model_copy(deep=True) if fallback_list else None
            )

        chosen: List[ClaimItem] = []
        if verified_pool:
            if round_num == 1:
                role_order = {
                    "bull": (bucket_fund + bucket_quote, bucket_news + verified_pool),
                    "bear": (bucket_news + bucket_quote, bucket_macro + verified_pool),
                    "neutral": (bucket_macro + bucket_news, bucket_quote + verified_pool),
                }[agent]
            else:
                role_order = {
                    "bull": (bucket_news + bucket_quote, bucket_fund + verified_pool),
                    "bear": (bucket_quote + bucket_fund, bucket_news + verified_pool),
                    "neutral": (bucket_fund + bucket_macro, bucket_news + verified_pool),
                }[agent]

            c_primary = _pick_distinct(role_order[0], role_order[1])
            if c_primary is not None:
                chosen.append(c_primary)
            c_secondary = _pick_distinct(role_order[1], verified_pool)
            if c_secondary is not None and all(c.id != c_secondary.id for c in chosen):
                chosen.append(c_secondary)

        ver = verify_claims(chosen, evidence_pool)
        turn_ids = {c.id for c in chosen}
        checked_turn_claims = [c for c in ver.claims if c.id in turn_ids]
        verified_ratio = (
            round(sum(1 for c in checked_turn_claims if c.status == "verified") / max(1, len(checked_turn_claims)), 3)
            if checked_turn_claims
            else 1.0
        )

        c0 = chosen[0] if chosen else None
        c1 = chosen[1] if len(chosen) > 1 else None
        ev0 = ev_map.get(c0.evidence_ids[0]) if (c0 and c0.evidence_ids) else None
        ev1 = ev_map.get(c1.evidence_ids[0]) if (c1 and c1.evidence_ids) else None
        src0 = ev0.title if ev0 else "live market feeds"
        src1 = ev1.title if ev1 else "cross-checked filings"

        if debate.mode == "claim_check" and debate.claim_text:
            has_corroboration = any(
                "assessment: supported" in c.text.lower() or "corroborated by" in c.text.lower()
                for c in verified_pool
            )
            if has_corroboration:
                if agent == "bull":
                    raw_txt = (
                        f"Corroborating articles located across {src0}: {c0.text if c0 else debate.claim_text} "
                        f"Supporting market context ({src1}) should be weighed alongside official filings."
                    )
                elif agent == "bear":
                    raw_txt = (
                        f"Press matches in {src0} highlight material attention, yet primary NSE/BSE or SEBI filings "
                        f"must confirm full scope before treating this as settled fact."
                    )
                else:
                    raw_txt = (
                        f"Multi-platform cross-checking ({src0}) partially corroborates the claim headline, leaving execution "
                        f"and regulatory specifics pending exchange disclosure."
                    )
            else:
                if round_num == 1:
                    if agent == "bull":
                        raw_txt = (
                            f"Since live search found zero regulatory or press backing for the rumour, fundamental valuation "
                            f"for {debate.ticker} should stay anchored strictly on verified disclosures ({src0})."
                        )
                    elif agent == "bear":
                        raw_txt = (
                            f"Cross-checking across Google News, Bing News, and NSE/SEBI domains found zero corroboration for "
                            f"'{debate.claim_text[:100]}'. Rumour risk and reputational overhang cannot be dismissed until clarified."
                        )
                    else:
                        raw_txt = (
                            f"Automated cross-platform scan across news and regulatory registries found no confirming evidence; "
                            f"the claim remains unverified with strict separation from price facts."
                        )
                else:
                    if agent == "bull":
                        raw_txt = (
                            f"Countering Bear R1 rumour risk, the absence of SEBI or exchange notices reinforces that unverified claims "
                            f"lack evidentiary weight against audited financial disclosures ({src0})."
                        )
                    elif agent == "bear":
                        raw_txt = (
                            f"Even if unconfirmed, retail and social volatility around unverified headlines can trigger short-term "
                            f"liquidity swings if management has not issued an exchange clarification."
                        )
                    else:
                        raw_txt = (
                            f"Synthesis keeps the claim quarantined as unverified while monitoring NSE/BSE corporate announcement "
                            f"feeds for any formal response regarding {debate.ticker}."
                        )
        else:
            snippet0 = c0.text if c0 else f"Live session quote data tracked for {debate.ticker}."
            snippet1 = c1.text if c1 else ""
            if round_num == 1:
                if agent == "bull":
                    raw_txt = (
                        f"Constructive Thesis ({src0}): {snippet0}"
                        + (f" Additionally, {src1} confirms: {snippet1}" if snippet1 else "")
                    )
                elif agent == "bear":
                    raw_txt = (
                        f"Key Risk & Valuation Check ({src0}): {snippet0}"
                        + (f" Downside caution highlighted by {src1}: {snippet1}" if snippet1 else "")
                    )
                else:
                    raw_txt = (
                        f"Balanced Baseline across {len(evidence_pool)} live sources ({src0}): {snippet0}"
                        + (f" Alongside {src1}: {snippet1}" if snippet1 else "")
                    )
            else:
                target_agent = "bear" if agent == "bull" else ("bull" if agent == "bear" else "bull")
                opp_prev = next((m for m in reversed(prior_messages) if m.agent == target_agent and m.round == 1), None)
                opp_focus = opp_prev.claims[0].text[:110] if (opp_prev and opp_prev.claims) else "prior round concerns"
                if agent == "bull":
                    raw_txt = (
                        f"Rebuttal to Bear Case (\"{(opp_prev.text[:100] + '...') if opp_prev else opp_focus}\"): "
                        f"Fresh check of {src0} reinforces resilience — {snippet0}"
                        + (f" ({src1}: {snippet1})" if snippet1 else "")
                    )
                elif agent == "bear":
                    raw_txt = (
                        f"Rebuttal to Bull Case: While constructive drivers exist, margin/cycle headwinds visible in {src0} "
                        f"warrant caution — {snippet0}"
                        + (f" ({src1}: {snippet1})" if snippet1 else "")
                    )
                else:
                    raw_txt = (
                        f"Cross-Examination Synthesis ({src0}): Weighing Bull momentum against Bear sensitivity shows that "
                        f"{snippet0}"
                        + (f" Further context ({src1}): {snippet1}" if snippet1 else "")
                    )

        guarded = enforce_guardrails(raw_txt, agent_name=agent)
        pub_claims = [
            ClaimPublic(
                id=c.id,
                type=c.type,
                text=c.text,
                evidence_ids=c.evidence_ids,
                status=c.status,
                formula=c.formula,
                supports=c.supports,
            )
            for c in checked_turn_claims
        ]
        msg = DebateMessageModel(
            id=str(uuid.uuid4()),
            agent=agent,
            round=round_num,
            text=guarded.text,
            claims=pub_claims,
            verified_ratio=verified_ratio,
            flagged=verified_ratio < 1.0,
            created_at=_now_iso(),
        )
        return msg, checked_turn_claims

    def _run_judge(
        self,
        *,
        debate: DebateRecordModel,
        messages: List[DebateMessageModel],
        verified_pool: List[ClaimItem],
        context_note: str = "",
        platforms_checked: Optional[List[str]] = None,
    ) -> DebateVerdictModel:
        bull_ids = list(
            dict.fromkeys(c.id for m in messages if m.agent == "bull" for c in m.claims if c.status == "verified")
        )
        bear_raw = list(
            dict.fromkeys(c.id for m in messages if m.agent == "bear" for c in m.claims if c.status == "verified")
        )
        # Keep Bull and Bear claim lists distinct so verdict sides never show identical IDs
        bear_ids = [cid for cid in bear_raw if cid not in set(bull_ids[:2])] or bear_raw

        # Pull baseline probability from forecast engine if cached/available (informational),
        # otherwise compute signal-weighted baseline from live metrics in context_note / verified_pool
        base_prob = 0.54 if debate.mode == "thesis" else 0.22
        forecast_used = False
        try:
            from app.forecast.store import forecast_store

            existing = forecast_store.list_forecasts(ticker=debate.ticker, kind="live", limit=1)
            if existing and debate.mode == "thesis":
                base_prob = float(existing[0].probability)
                forecast_used = True
        except Exception:
            pass

        if not forecast_used and debate.mode == "thesis" and verified_pool:
            score = 0.50
            combined_text = " ".join(c.text.lower() for c in verified_pool)
            import re as _re

            m_ret = _re.search(r"price return is ([+-]?\d+(?:\.\d+)?)%", combined_text)
            if m_ret:
                ret_v = float(m_ret.group(1))
                score += max(-0.14, min(0.14, ret_v / 100.0))
            m_roe = _re.search(r"roe\) stands at (\d+(?:\.\d+)?)%", combined_text)
            if m_roe and float(m_roe.group(1)) >= 14.0:
                score += 0.05
            m_rev = _re.search(r"revenue growth is ([+-]?\d+(?:\.\d+)?)%", combined_text)
            if m_rev:
                rg = float(m_rev.group(1))
                score += 0.04 if rg > 5.0 else (-0.04 if rg < 0 else 0.0)
            if "scores bullish" in combined_text:
                score += 0.05
            elif "scores bearish" in combined_text:
                score -= 0.05
            base_prob = max(0.25, min(0.80, round(score, 2)))

        if self._llm.is_configured:
            try:
                transcript = "\n".join(
                    f"[{m.agent.upper()} R{m.round}] (verified_ratio={m.verified_ratio}): {m.text}"
                    for m in messages
                )
                res = self._llm.generate_structured(
                    system_prompt=(
                        "You are the Judge Agent. Synthesize the 2-round debate using ONLY verified claims. "
                        "Note: probability is an informational view (the Forecast Engine is source of truth). "
                        "Provide 2 concrete 'change_my_mind' triggers. No investment advice. "
                        "Return JSON: {\"stance\": \"favourable|unfavourable|mixed\", \"probability\": 0.05..0.95, "
                        "\"for_ids\": [...], \"against_ids\": [...], \"change_my_mind\": [\"...\", \"...\"]}."
                    ),
                    user_prompt=f"Ticker: {debate.ticker} | Mode: {debate.mode}\nTranscript:\n{transcript}",
                    response_model=_LLMJudgeOut,
                    tier="strong",
                    temperature=0.0,
                    agent_name="judge",
                    action_name="debate_verdict",
                )
                prob = max(0.05, min(0.95, round(float(res.data.probability), 2)))
                cmm = [
                    enforce_guardrails(item, llm_client=self._llm, agent_name="judge").text
                    for item in (res.data.change_my_mind or [])[:4]
                ]
                return DebateVerdictModel(
                    stance=res.data.stance,
                    probability=prob,
                    rationale=context_note or f"Verified synthesis across {len(messages)} turns for {debate.ticker}.",
                    **{
                        "for": res.data.for_ids or bull_ids[:3],
                        "against": res.data.against_ids or bear_ids[:3],
                        "change_my_mind": cmm or ["Material quarterly earnings surprise vs consensus"],
                    },
                )
            except Exception as exc:
                logger.warning("Judge LLM fallback: %s", exc)

        plat_str = ", ".join(platforms_checked or ["Yahoo Finance", "Google News", "Bing News"])
        if debate.mode == "claim_check":
            has_corroboration = any(
                "assessment: supported" in c.text.lower() or "corroborated by" in c.text.lower()
                for c in verified_pool
            )
            if has_corroboration:
                stance = "favourable"
                base_prob = max(base_prob, 0.72)
                cmm = [
                    "Official NSE/BSE corporate filing contradicting press reports",
                    "Updated regulatory clarification from SEBI or RBI",
                ]
                rationale = (
                    f"Cross-checking across {plat_str} located corroborating news reporting on the claim. "
                    "Informational credibility is favourable pending primary exchange filing verification."
                )
            else:
                stance = "unfavourable"
                cmm = [
                    "Official filing on NSE/BSE or SEBI circular confirming the claim",
                    "Corroboration from at least two major regulated financial news outlets",
                ]
                rationale = (
                    f"Cross-checking across {plat_str} returned zero corroborating trusted articles or regulatory disclosures. "
                    "The claim remains unverified and is not incorporated into forecasts or portfolio weights."
                )
        else:
            stance = "favourable" if base_prob >= 0.58 else ("unfavourable" if base_prob <= 0.42 else "mixed")
            cmm = [
                f"Quarterly revenue or margin trajectory shifting > 150 bps for {debate.ticker}",
                "Verified regulatory or macro policy change affecting sector earnings",
            ]
            rationale = (
                f"Synthesized {len(verified_pool)} verified evidence claims across {plat_str}. "
                + (f"Market & fundamentals summary — {context_note}. " if context_note else "")
                + f"Judge view is {stance} ({int(round(base_prob * 100))}% informational)."
            )

        return DebateVerdictModel(
            stance=stance,
            probability=max(0.05, min(0.95, round(base_prob, 2))),
            rationale=enforce_guardrails(rationale, agent_name="judge").text,
            **{
                "for": bull_ids[:3],
                "against": bear_ids[:3],
                "change_my_mind": cmm,
            },
        )

    def run_debate(
        self,
        debate_id: str,
        *,
        user_id: str,
        request_id: Optional[str] = None,
        emit: Optional[Callable[[str, dict], None]] = None,
    ) -> DebateRecordModel:
        debate = debate_store.get(debate_id, user_id=user_id)
        if debate is None:
            raise ValueError(f"Debate {debate_id} not found")

        def _emit(evt: str, data: dict) -> None:
            if emit is not None:
                emit(evt, data)

        # Replay cleanly if already completed
        if debate.messages and debate.verdict is not None:
            for r in (1, 2):
                r_msgs = [m for m in debate.messages if m.round == r]
                if r_msgs:
                    _emit("round", {"n": r})
                    for m in r_msgs:
                        _emit(
                            "message",
                            {
                                "agent": m.agent,
                                "round": m.round,
                                "text": m.text,
                                "claims": [c.model_dump() for c in m.claims],
                                "verified_ratio": m.verified_ratio,
                            },
                        )
            _emit("verdict", debate.verdict.model_dump(by_alias=True))
            _emit(
                "done",
                {
                    "debate_id": debate.id,
                    "platforms_checked": debate.platforms_checked,
                    "evidence": [e.model_dump() for e in debate.evidence],
                },
            )
            return debate

        verified_pool, evidence_pool, context_note, platforms_checked = self._prepare_evidence(debate, user_id)
        messages: List[DebateMessageModel] = []
        all_claims: Dict[str, ClaimItem] = {c.id: c for c in verified_pool}

        for round_num in (1, 2):
            _emit("round", {"n": round_num})
            for agent in ("bull", "bear", "neutral"):
                msg, turn_claims = self._run_turn(
                    agent=agent,  # type: ignore[arg-type]
                    round_num=round_num,
                    debate=debate,
                    verified_pool=verified_pool,
                    evidence_pool=evidence_pool,
                    prior_messages=messages,
                    context_note=context_note,
                )
                for tc in turn_claims:
                    all_claims[tc.id] = tc
                messages.append(msg)
                _emit(
                    "message",
                    {
                        "agent": msg.agent,
                        "round": msg.round,
                        "text": msg.text,
                        "claims": [c.model_dump() for c in msg.claims],
                        "verified_ratio": msg.verified_ratio,
                    },
                )

        verdict = self._run_judge(
            debate=debate,
            messages=messages,
            verified_pool=verified_pool,
            context_note=context_note,
            platforms_checked=platforms_checked,
        )
        pub_evidence = [
            EvidencePublic(
                id=ev.id,
                source_type=ev.source_type,
                title=ev.title,
                url=ev.url,
                retrieved_at=ev.retrieved_at,
                page=ev.page,
                passage=ev.passage[:300],
            )
            for ev in evidence_pool
        ]
        completed = debate.model_copy(
            update={
                "messages": messages,
                "verdict": verdict,
                "evidence": pub_evidence,
                "platforms_checked": platforms_checked,
            }
        )
        debate_store.save_completed(
            user_id=user_id,
            debate=completed,
            all_claims=list(all_claims.values()),
            evidence=evidence_pool,
        )

        log_ai_activity(
            agent="judge",
            action="debate_verdict",
            model=self._llm.resolve_model("strong") if self._llm.is_configured else "deterministic",
            summary=f"Debate {completed.ticker} ({completed.mode}): {verdict.stance} ({int(verdict.probability * 100)}%) across {len(platforms_checked)} platforms",
            user_id=user_id,
            request_id=request_id,
            status="ok",
        )

        _emit("verdict", verdict.model_dump(by_alias=True))
        _emit(
            "done",
            {
                "debate_id": completed.id,
                "platforms_checked": platforms_checked,
                "evidence": [e.model_dump() for e in pub_evidence],
            },
        )
        return completed

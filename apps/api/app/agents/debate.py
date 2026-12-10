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
            if verified:
                return (
                    verified,
                    ev_items,
                    f"Cross-checked {len(ev_items)} live sources across {', '.join(platforms_checked)} for {debate.ticker}.",
                    platforms_checked,
                )
        except Exception as exc:
            logger.warning("Live debate gather failed for %s, checking stored reports: %s", debate.ticker, exc)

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

        # Dynamic evidence-driven turn builder (uses live multi-platform claims & cited sources)
        idx_offset = {"bull": 0, "bear": 1, "neutral": 2}[agent]
        if round_num == 2:
            idx_offset += 1

        chosen: List[ClaimItem] = []
        if verified_pool:
            primary = verified_pool[idx_offset % len(verified_pool)].model_copy(deep=True)
            chosen.append(primary)
            if len(verified_pool) > 1:
                secondary = verified_pool[(idx_offset + 2) % len(verified_pool)].model_copy(deep=True)
                if secondary.id != primary.id:
                    chosen.append(secondary)
            if round_num == 2 and opposing_claims:
                opp = opposing_claims[0]
                if opp.id != chosen[0].id:
                    rebut_claim = ClaimItem(
                        id=str(uuid.uuid4()),
                        type="inference",
                        text=f"{agent.capitalize()} rebuttal weighing {opp.id[:8]} against live verified evidence (AI inference).",
                        evidence_ids=[],
                        supports=[chosen[0].id],
                    )
                    chosen.append(rebut_claim)

        ver = verify_claims(chosen + verified_pool[:1] if any(c.type == "inference" for c in chosen) else chosen, evidence_pool)
        turn_ids = {c.id for c in chosen}
        checked_turn_claims = [c for c in ver.claims if c.id in turn_ids]
        verified_ratio = (
            round(sum(1 for c in checked_turn_claims if c.status == "verified") / max(1, len(checked_turn_claims)), 3)
            if checked_turn_claims
            else 1.0
        )

        c0 = chosen[0] if chosen else None
        c1 = chosen[1] if len(chosen) > 1 and chosen[1].type != "inference" else None
        ev0 = ev_map.get(c0.evidence_ids[0]) if (c0 and c0.evidence_ids) else None
        ev1 = ev_map.get(c1.evidence_ids[0]) if (c1 and c1.evidence_ids) else None
        src0 = ev0.title if ev0 else "live market feeds"
        src1 = ev1.title if ev1 else src0

        if debate.mode == "claim_check" and debate.claim_text:
            has_corroboration = any(
                "assessment: supported" in c.text.lower() or "corroborated by" in c.text.lower()
                for c in verified_pool
            )
            if has_corroboration:
                if agent == "bull":
                    raw_txt = (
                        f"Cross-platform search surfaced corroborating reporting from {src0}: "
                        f"{c0.text if c0 else debate.claim_text} [{c0.id[:8] if c0 else 'web'}]."
                    )
                elif agent == "bear":
                    raw_txt = (
                        f"Even with press matches ({src0}), investors should still confirm whether primary NSE/BSE or SEBI filings "
                        f"match the full claim scope [{c0.id[:8] if c0 else 'web'}]."
                    )
                else:
                    raw_txt = (
                        f"Cross-checking across web press and regulatory domains ({src0}) supports parts of the claim, "
                        f"subject to official filing updates [{c0.id[:8] if c0 else 'web'}]."
                    )
            else:
                if agent == "bull":
                    raw_txt = (
                        f"Any upside or turnaround thesis must remain strictly grounded in verified disclosures rather than unconfirmed rumours "
                        f"[{c0.id[:8] if c0 else 'shield'}]."
                    )
                elif agent == "bear":
                    raw_txt = (
                        f"Cross-checking across Google News, Bing News, and NSE/SEBI domains found zero corroboration for "
                        f"'{debate.claim_text[:90]}' [{c0.id[:8] if c0 else 'shield'}]."
                    )
                else:
                    raw_txt = (
                        f"No trusted regulatory notice or business press article confirmed the claim across checked platforms; "
                        f"status stays unverified [{c0.id[:8] if c0 else 'shield'}]."
                    )
        else:
            snippet0 = c0.text if c0 else f"live quotes for {debate.ticker}"
            snippet1 = c1.text if c1 else ""
            if round_num == 1:
                if agent == "bull":
                    raw_txt = (
                        f"Bullish case grounded in {src0}: {snippet0}"
                        + (f" Supporting context ({src1}): {snippet1}" if snippet1 else "")
                        + f" [{c0.id[:8] if c0 else 'ev'}]."
                    )
                elif agent == "bear":
                    raw_txt = (
                        f"Bearish risk check from {src0}: {snippet0}"
                        + (f" Cross-platform news ({src1}) warrants caution: {snippet1}" if snippet1 else "")
                        + f" [{c0.id[:8] if c0 else 'ev'}]."
                    )
                else:
                    raw_txt = (
                        f"Neutral synthesis across {len(evidence_pool)} live sources ({src0}): {snippet0}"
                        + (f" Alongside {src1}: {snippet1}" if snippet1 else "")
                        + f" [{c0.id[:8] if c0 else 'ev'}]."
                    )
            else:
                opp_claim = opposing_claims[0] if opposing_claims else None
                opp_ref = opp_claim.id[:8] if opp_claim else "prior"
                opp_snip = (opp_claim.text[:90] + "...") if opp_claim and len(opp_claim.text) > 90 else (opp_claim.text if opp_claim else "prior argument")
                if agent == "bull":
                    raw_txt = (
                        f"Rebutting [{opp_ref}] ('{opp_snip}'), {src0} shows: {snippet0} "
                        f"[{c0.id[:8] if c0 else 'ev'}]."
                    )
                elif agent == "bear":
                    raw_txt = (
                        f"Challenging [{opp_ref}] ('{opp_snip}'), downside sensitivity remains anchored by {src0}: {snippet0} "
                        f"[{c0.id[:8] if c0 else 'ev'}]."
                    )
                else:
                    raw_txt = (
                        f"Weighing [{opp_ref}] against live evidence from {src0}: {snippet0} "
                        f"[{c0.id[:8] if c0 else 'ev'}]."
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
    ) -> DebateVerdictModel:
        bull_ids = list(
            dict.fromkeys(c.id for m in messages if m.agent == "bull" for c in m.claims if c.status == "verified")
        )
        bear_ids = list(
            dict.fromkeys(c.id for m in messages if m.agent == "bear" for c in m.claims if c.status == "verified")
        )

        # Pull baseline probability from forecast engine if cached/available (informational)
        base_prob = 0.54 if debate.mode == "thesis" else 0.22
        try:
            from app.forecast.store import forecast_store

            existing = forecast_store.list_forecasts(ticker=debate.ticker, kind="live", limit=1)
            if existing and debate.mode == "thesis":
                base_prob = float(existing[0].probability)
        except Exception:
            pass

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
                    **{
                        "for": res.data.for_ids or bull_ids[:3],
                        "against": res.data.against_ids or bear_ids[:3],
                        "change_my_mind": cmm or ["Material quarterly earnings surprise vs consensus"],
                    },
                )
            except Exception as exc:
                logger.warning("Judge LLM fallback: %s", exc)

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
            else:
                stance = "unfavourable"
                cmm = [
                    "Official filing on NSE/BSE or SEBI circular confirming the claim",
                    "Corroboration from at least two major regulated financial news outlets",
                ]
        else:
            stance = "favourable" if base_prob >= 0.58 else ("unfavourable" if base_prob <= 0.42 else "mixed")
            cmm = [
                f"Quarterly revenue or margin trajectory shifting > 150 bps for {debate.ticker}",
                "Verified regulatory or macro policy change affecting sector earnings",
            ]

        return DebateVerdictModel(
            stance=stance,
            probability=max(0.05, min(0.95, round(base_prob, 2))),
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

        verdict = self._run_judge(debate=debate, messages=messages, verified_pool=verified_pool)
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

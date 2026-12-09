import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from app.agents.schemas import (
    ClaimPublic,
    EvidenceExplorerRow,
    EvidencePublic,
    ResearchReportResponse,
    ResearchReportSections,
    ResearchSummaryItem,
)
from app.citations.verifier import ClaimItem, EvidenceItem
from app.db.client import get_supabase_client

logger = logging.getLogger(__name__)


class ResearchStore:
    """Stores research reports, claims, evidence, and flagged items in Supabase + in-memory fallback."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._reports: Dict[str, tuple[str, ResearchReportResponse]] = {}
        self._flagged: List[Dict[str, str]] = []

    def save_flagged_item(
        self,
        *,
        user_id: str,
        kind: str,
        source: str,
        removed_text: str,
        reason: str,
        severity: str = "high",
    ) -> None:
        record = {
            "id": str(uuid.uuid4()),
            "user_id": user_id,
            "kind": kind,
            "source": source[:300],
            "removed_text": removed_text[:1000],
            "reason": reason[:500],
            "severity": severity,
            "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        with self._lock:
            self._flagged.insert(0, record)
            del self._flagged[200:]

        client = get_supabase_client()
        if client is not None:
            try:
                client.table("flagged_items").insert(
                    {
                        "id": record["id"],
                        "user_id": user_id,
                        "kind": kind,
                        "source": record["source"],
                        "removed_text": record["removed_text"],
                        "reason": record["reason"],
                        "severity": severity,
                    }
                ).execute()
            except Exception as exc:
                logger.debug("Supabase flagged_items insert skipped: %s", exc)

    def save_report(
        self,
        *,
        user_id: str,
        report: ResearchReportResponse,
        claims: List[ClaimItem],
        evidence: List[EvidenceItem],
    ) -> None:
        with self._lock:
            self._reports[report.id] = (user_id, report)

        client = get_supabase_client()
        if client is None:
            return
        try:
            client.table("research_reports").insert(
                {
                    "id": report.id,
                    "user_id": user_id,
                    "ticker": report.ticker,
                    "content": {
                        "company_name": report.company_name,
                        "sections": report.sections.model_dump(),
                    },
                    "citation_score": report.citation_score,
                    "total_claims": report.total_claims,
                    "verified_claims": report.verified_claims,
                    "created_at": report.created_at,
                }
            ).execute()

            if evidence:
                ev_rows = [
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
                client.table("evidence").upsert(ev_rows).execute()

            if claims:
                clm_rows = [
                    {
                        "id": clm.id,
                        "user_id": user_id,
                        "report_id": report.id,
                        "type": clm.type,
                        "text": clm.text,
                        "evidence_ids": clm.evidence_ids,
                        "formula": clm.formula,
                        "supports": clm.supports,
                        "status": clm.status,
                    }
                    for clm in claims
                ]
                client.table("claims").upsert(clm_rows).execute()
        except Exception as exc:
            logger.debug("Supabase research persistence skipped: %s", exc)

    def get_report(self, report_id: str, user_id: str) -> Optional[ResearchReportResponse]:
        with self._lock:
            entry = self._reports.get(report_id)
            if entry and entry[0] == user_id:
                return entry[1]

        client = get_supabase_client()
        if client is None:
            return None
        try:
            res = (
                client.table("research_reports")
                .select("*")
                .eq("id", report_id)
                .eq("user_id", user_id)
                .limit(1)
                .execute()
            )
            if not res.data:
                return None
            row = res.data[0]
            clm_res = (
                client.table("claims")
                .select("*")
                .eq("report_id", report_id)
                .eq("user_id", user_id)
                .execute()
            )
            claims = [
                ClaimPublic(
                    id=c["id"],
                    type=c["type"],
                    text=c["text"],
                    evidence_ids=c.get("evidence_ids") or [],
                    status=c["status"],
                    formula=c.get("formula"),
                    supports=c.get("supports") or [],
                )
                for c in (clm_res.data or [])
            ]
            ev_ids = list({eid for c in claims for eid in c.evidence_ids})
            evidence: List[EvidencePublic] = []
            if ev_ids:
                ev_res = (
                    client.table("evidence")
                    .select("id,source_type,title,url,retrieved_at,page,passage")
                    .in_("id", ev_ids)
                    .eq("user_id", user_id)
                    .execute()
                )
                evidence = [EvidencePublic(**ev) for ev in (ev_res.data or [])]
            content = row.get("content") or {}
            sections = ResearchReportSections(**(content.get("sections") or {}))
            report = ResearchReportResponse(
                id=row["id"],
                ticker=row["ticker"],
                company_name=content.get("company_name") or row["ticker"],
                citation_score=float(row.get("citation_score") or 0.0),
                total_claims=int(row.get("total_claims") or len(claims)),
                verified_claims=int(row.get("verified_claims") or 0),
                created_at=str(row.get("created_at") or ""),
                sections=sections,
                claims=claims,
                evidence=evidence,
            )
            with self._lock:
                self._reports[report.id] = (user_id, report)
            return report
        except Exception as exc:
            logger.debug("Supabase get_report skipped: %s", exc)
            return None

    def list_reports(
        self,
        user_id: str,
        ticker: Optional[str] = None,
    ) -> List[ResearchSummaryItem]:
        results: Dict[str, ResearchSummaryItem] = {}
        with self._lock:
            for rep_id, (owner, rep) in self._reports.items():
                if owner != user_id:
                    continue
                if ticker and rep.ticker.upper() != ticker.upper():
                    continue
                results[rep_id] = ResearchSummaryItem(
                    id=rep.id,
                    ticker=rep.ticker,
                    company_name=rep.company_name,
                    citation_score=rep.citation_score,
                    total_claims=rep.total_claims,
                    verified_claims=rep.verified_claims,
                    created_at=rep.created_at,
                )

        client = get_supabase_client()
        if client is not None:
            try:
                query = (
                    client.table("research_reports")
                    .select("id,ticker,content,citation_score,total_claims,verified_claims,created_at")
                    .eq("user_id", user_id)
                    .order("created_at", desc=True)
                    .limit(30)
                )
                if ticker:
                    query = query.eq("ticker", ticker.upper())
                res = query.execute()
                for row in res.data or []:
                    content = row.get("content") or {}
                    results.setdefault(
                        row["id"],
                        ResearchSummaryItem(
                            id=row["id"],
                            ticker=row["ticker"],
                            company_name=content.get("company_name") or row["ticker"],
                            citation_score=float(row.get("citation_score") or 0.0),
                            total_claims=int(row.get("total_claims") or 0),
                            verified_claims=int(row.get("verified_claims") or 0),
                            created_at=str(row.get("created_at") or ""),
                        ),
                    )
            except Exception as exc:
                logger.debug("Supabase list_reports skipped: %s", exc)

        return sorted(results.values(), key=lambda r: r.created_at, reverse=True)

    def list_evidence_claims(
        self,
        user_id: str,
        report_id: Optional[str] = None,
        status: Optional[str] = None,
    ) -> List[EvidenceExplorerRow]:
        rows: List[EvidenceExplorerRow] = []
        if report_id:
            rep = self.get_report(report_id, user_id)
            if rep is None:
                return []
            reports = [rep]
        else:
            summaries = self.list_reports(user_id)
            reports = [r for s in summaries if (r := self.get_report(s.id, user_id)) is not None]

        for rep in reports:
            ev_map = {e.id: e for e in rep.evidence}
            for clm in rep.claims:
                if status and clm.status != status:
                    continue
                ev_list = [ev_map[eid] for eid in clm.evidence_ids if eid in ev_map]
                rows.append(
                    EvidenceExplorerRow(
                        report_id=rep.id,
                        ticker=rep.ticker,
                        claim=clm,
                        evidence=ev_list,
                    )
                )
        return rows


research_store = ResearchStore()

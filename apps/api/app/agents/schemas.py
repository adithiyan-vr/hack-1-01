from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ClaimPublic(BaseModel):
    id: str
    type: Literal["fact", "computed", "inference"]
    text: str
    evidence_ids: List[str] = Field(default_factory=list)
    status: Literal["verified", "unverified"]
    formula: Optional[str] = None
    supports: List[str] = Field(default_factory=list)


class EvidencePublic(BaseModel):
    id: str
    source_type: Literal["filing", "news", "price_data", "statement", "user_upload", "web"]
    title: str
    url: str
    retrieved_at: str
    page: Optional[int] = None
    passage: str


class ReportBullet(BaseModel):
    text: str
    claim_ids: List[str] = Field(default_factory=list)


class ResearchReportSections(BaseModel):
    overview: List[ReportBullet] = Field(default_factory=list)
    financials: List[ReportBullet] = Field(default_factory=list)
    strengths: List[ReportBullet] = Field(default_factory=list)
    weaknesses: List[ReportBullet] = Field(default_factory=list)
    opportunities: List[ReportBullet] = Field(default_factory=list)
    risks: List[ReportBullet] = Field(default_factory=list)


class ResearchReportResponse(BaseModel):
    id: str
    ticker: str
    company_name: str
    citation_score: float
    total_claims: int
    verified_claims: int
    created_at: str
    sections: ResearchReportSections
    claims: List[ClaimPublic]
    evidence: List[EvidencePublic]


class ResearchSummaryItem(BaseModel):
    id: str
    ticker: str
    company_name: str
    citation_score: float
    total_claims: int
    verified_claims: int
    created_at: str


class EvidenceExplorerRow(BaseModel):
    report_id: str
    ticker: str
    claim: ClaimPublic
    evidence: List[EvidencePublic]

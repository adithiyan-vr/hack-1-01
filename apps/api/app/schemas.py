from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Dict[str, Any] = Field(default_factory=dict)
    request_id: str


class ApiErrorEnvelope(BaseModel):
    error: ErrorDetail


class DataFreshnessMeta(BaseModel):
    source: str
    as_of: str
    stale: bool = False
    cached: bool = False


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"] = "ok"
    version: str
    timestamp: str


class MarketStatusResponse(BaseModel):
    open: bool
    session: str = "9:15-15:30 IST"
    next_change: str
    holiday_note: str = "NSE regular hours Mon–Fri; market holidays not tracked"


class IndexSeriesPoint(BaseModel):
    date: str
    value: float


class MarketIndexSummary(BaseModel):
    symbol: str
    name: str
    value: float
    change: float
    change_pct: float
    series: List[IndexSeriesPoint]


class MarketIndicesResponse(BaseModel):
    indices: List[MarketIndexSummary]
    meta: DataFreshnessMeta


class MoverItem(BaseModel):
    ticker: str
    name: str
    sector: str
    price: float
    change: float
    change_pct: float
    volume: Optional[int] = None


class MarketMoversResponse(BaseModel):
    gainers: List[MoverItem]
    losers: List[MoverItem]
    meta: DataFreshnessMeta


class NewsItem(BaseModel):
    id: str
    title: str
    source: str
    url: str
    published_at: str
    ticker: Optional[str] = None
    summary: Optional[str] = None


class MarketNewsResponse(BaseModel):
    items: List[NewsItem]
    meta: DataFreshnessMeta


class QuoteResponse(BaseModel):
    ticker: str
    name: str
    sector: str
    price: float
    change: float
    change_pct: float
    day_high: float
    day_low: float
    volume: int
    pe_ratio: Optional[float] = None
    market_cap_cr: Optional[float] = None
    meta: DataFreshnessMeta


class HistoryBar(BaseModel):
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: int


class HistoryResponse(BaseModel):
    ticker: str
    range: str
    bars: List[HistoryBar]
    meta: DataFreshnessMeta


class CompanySearchItem(BaseModel):
    ticker: str
    name: str
    sector: str
    alias_code: Optional[str] = None
    in_nifty50: bool = True


class Forecast(BaseModel):
    id: str
    ticker: str
    kind: Literal["live", "backtest"] = "live"
    horizon_days: int = 20
    probability: float
    baseline_probability: float
    llm_adjustment_pp: float = 0.0
    adjustment_reason: str = ""
    confidence: Literal["low", "medium", "high"]
    status: Literal["awaiting_outcome", "resolved"] = "awaiting_outcome"
    made_at: str
    resolves_at: str
    actual_outperformed: Optional[bool] = None


class ReliabilityBin(BaseModel):
    bin_label: str
    predicted_mean: float
    observed_freq: float
    count: int


class ForecastMetricsResponse(BaseModel):
    brier: float
    log_loss: float
    base_rate_brier: float
    n: int
    reliability_bins: List[ReliabilityBin]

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


# ===== Phase 2 M2 Schemas =====

class ActivityLogItem(BaseModel):
    id: str
    request_id: str
    agent: str
    action: str
    model: str
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    cache_hit: bool = False
    status: Literal["ok", "flagged", "error"] = "ok"
    summary: str
    created_at: str


class PortfolioHolding(BaseModel):
    ticker: str
    name: str
    sector: str
    quantity: float
    avg_price: float
    current_price: float
    market_value: float
    pnl: float
    pnl_pct: float
    weight_pct: float


class SectorAllocation(BaseModel):
    sector: str
    weight_pct: float
    value: float


class PaperTrade(BaseModel):
    id: str
    ticker: str
    side: Literal["buy", "sell"]
    quantity: float
    price: float
    source: Literal["manual", "ai"] = "manual"
    created_at: str


class PortfolioResponse(BaseModel):
    cash: float
    initial_capital: float
    invested_value: float
    total_value: float
    total_pnl: float
    total_pnl_pct: float
    day_pnl: float
    day_pnl_pct: float
    holdings: List[PortfolioHolding]
    sector_allocation: List[SectorAllocation]
    recent_trades: List[PaperTrade] = Field(default_factory=list)
    meta: DataFreshnessMeta


class PortfolioLimits(BaseModel):
    max_stock_pct: float
    max_sector_pct: float
    min_cash_pct: float
    min_holdings: int
    max_holdings: int


class TradeOrderRequest(BaseModel):
    ticker: str
    side: Literal["buy", "sell"]
    quantity: float = Field(..., gt=0)


class ProposedTrade(BaseModel):
    ticker: str
    name: str
    sector: str
    side: Literal["buy", "sell"]
    quantity: int
    estimated_price: float
    estimated_value: float
    reason: str


class PortfolioAiBuildResponse(BaseModel):
    proposed_trades: List[ProposedTrade]
    expected_cash_pct: float
    expected_holdings_count: int
    summary: str
    within_limits: bool


class RiskCorrelationPair(BaseModel):
    pair: str
    correlation: float


class SectorConcentration(BaseModel):
    sector: str
    weight_pct: float


class RiskSummaryResponse(BaseModel):
    max_drawdown_pct: float
    annualized_vol_pct: float
    beta_vs_nifty: float
    hhi_concentration: float
    diversification_score: int
    sector_concentrations: List[SectorConcentration] = Field(default_factory=list)
    top_correlations: List[RiskCorrelationPair] = Field(default_factory=list)
    assumptions: List[str] = Field(default_factory=list)


class RiskStressHoldingImpact(BaseModel):
    ticker: str
    sector: str
    current_value: float
    estimated_change_pct: float
    estimated_pnl: float


class RiskStressScenarioInput(BaseModel):
    type: Literal["market_fall", "sector", "rate_hike", "replay"]
    params: Dict[str, Any] = Field(default_factory=dict)


class RiskStressRequest(BaseModel):
    scenario_text: Optional[str] = None
    scenario: Optional[RiskStressScenarioInput] = None


class RiskStressResponse(BaseModel):
    scenario_label: str
    scenario_type: Literal["market_fall", "sector", "rate_hike", "replay"]
    portfolio_impact_pct: float
    portfolio_impact_inr: float
    projected_value_inr: float
    holdings_impact: List[RiskStressHoldingImpact]
    assumptions: List[str]
    explanation: str


class ReplayPoint(BaseModel):
    date: str
    portfolio_indexed: float
    nifty_indexed: float


class RiskReplayResponse(BaseModel):
    scenario: str
    title: str
    period: str
    portfolio_drawdown_pct: float
    nifty_drawdown_pct: float
    worst_day_pct: float
    series: List[ReplayPoint]
    assumptions: List[str]
    summary: str


class WatchlistItem(BaseModel):
    ticker: str
    name: Optional[str] = None
    sector: Optional[str] = None
    added_at: str


class WatchlistAddRequest(BaseModel):
    ticker: str

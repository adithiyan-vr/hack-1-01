export type ApiErrorCode =
  | 'UNAUTHENTICATED'
  | 'FORBIDDEN'
  | 'VALIDATION_ERROR'
  | 'NOT_FOUND'
  | 'LIMIT_VIOLATION'
  | 'RATE_LIMITED'
  | 'UPSTREAM_UNAVAILABLE'
  | 'CONTENT_BLOCKED'
  | 'INTERNAL';

export interface ApiErrorEnvelope {
  error: {
    code: ApiErrorCode;
    message: string;
    details: Record<string, unknown>;
    request_id: string;
  };
}

export class ApiError extends Error {
  readonly code: ApiErrorCode | string;
  readonly status: number;
  readonly details: Record<string, unknown>;
  readonly requestId?: string;

  constructor(
    message: string,
    status: number,
    code: ApiErrorCode | string = 'INTERNAL',
    details: Record<string, unknown> = {},
    requestId?: string
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

export interface DataFreshnessMeta {
  source: string;
  as_of: string;
  stale: boolean;
  cached: boolean;
}

export interface HealthResponse {
  status: 'ok' | 'degraded';
  version: string;
  timestamp: string;
}

export interface MarketStatusResponse {
  open: boolean;
  session: string;
  next_change: string;
  holiday_note?: string;
}

export interface IndexSeriesPoint {
  date: string;
  value: number;
}

export interface MarketIndexSummary {
  symbol: string;
  name: string;
  value: number;
  change: number;
  change_pct: number;
  series: IndexSeriesPoint[];
}

export interface MarketIndicesResponse {
  indices: MarketIndexSummary[];
  meta: DataFreshnessMeta;
}

export interface MoverItem {
  ticker: string;
  name: string;
  sector: string;
  price: number;
  change: number;
  change_pct: number;
  volume?: number;
}

export interface MarketMoversResponse {
  gainers: MoverItem[];
  losers: MoverItem[];
  meta: DataFreshnessMeta;
}

export interface NewsItem {
  id: string;
  title: string;
  source: string;
  url: string;
  published_at: string;
  ticker?: string;
  summary?: string;
}

export interface MarketNewsResponse {
  items: NewsItem[];
  meta: DataFreshnessMeta;
}

export interface QuoteResponse {
  ticker: string;
  name: string;
  sector: string;
  price: number;
  change: number;
  change_pct: number;
  day_high: number;
  day_low: number;
  volume: number;
  pe_ratio?: number | null;
  market_cap_cr?: number | null;
  meta: DataFreshnessMeta;
}

export interface HistoryBar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface HistoryResponse {
  ticker: string;
  range: string;
  bars: HistoryBar[];
  meta: DataFreshnessMeta;
}

export interface CompanySearchItem {
  ticker: string;
  name: string;
  sector: string;
  alias_code: string | null;
  in_nifty50?: boolean;
}

export interface WatchlistItem {
  ticker: string;
  name?: string;
  sector?: string;
  added_at: string;
}

export interface Claim {
  id: string;
  type: 'fact' | 'computed' | 'inference';
  text: string;
  evidence_ids: string[];
  status: 'verified' | 'unverified';
  formula: string | null;
  supports: string[];
}

export interface Evidence {
  id: string;
  source_type: 'filing' | 'news' | 'price_data' | 'statement' | 'user_upload' | 'web';
  title: string;
  url: string;
  retrieved_at: string;
  page: number | null;
  passage: string;
}

export interface ReportBullet {
  text: string;
  claim_ids: string[];
}

export interface ResearchReportSections {
  overview: ReportBullet[];
  financials: ReportBullet[];
  strengths: ReportBullet[];
  weaknesses: ReportBullet[];
  opportunities: ReportBullet[];
  risks: ReportBullet[];
}

export interface ResearchReportResponse {
  id: string;
  ticker: string;
  company_name: string;
  citation_score: number;
  total_claims: number;
  verified_claims: number;
  created_at: string;
  sections: ResearchReportSections;
  claims: Claim[];
  evidence: Evidence[];
}

export interface Forecast {
  id: string;
  ticker: string;
  kind: 'live' | 'backtest';
  horizon_days: number;
  probability: number;
  baseline_probability: number;
  llm_adjustment_pp: number;
  adjustment_reason: string;
  confidence: 'low' | 'medium' | 'high';
  status: 'awaiting_outcome' | 'resolved';
  made_at: string;
  resolves_at: string;
  actual_outperformed: boolean | null;
}

export interface ReliabilityBin {
  bin_label: string;
  predicted_mean: number;
  observed_freq: number;
  count: number;
}

export interface ForecastMetricsResponse {
  brier: number;
  log_loss: number;
  base_rate_brier: number;
  n: number;
  reliability_bins: ReliabilityBin[];
}

export interface PortfolioHolding {
  ticker: string;
  name: string;
  sector: string;
  quantity: number;
  avg_price: number;
  current_price: number;
  market_value: number;
  pnl: number;
  pnl_pct: number;
  weight_pct: number;
}

export interface SectorAllocation {
  sector: string;
  weight_pct: number;
  value: number;
}

export interface PortfolioResponse {
  cash: number;
  initial_capital: number;
  invested_value: number;
  total_value: number;
  total_pnl: number;
  total_pnl_pct: number;
  day_pnl: number;
  day_pnl_pct: number;
  holdings: PortfolioHolding[];
  sector_allocation: SectorAllocation[];
  meta: DataFreshnessMeta;
}

export interface PortfolioLimits {
  max_stock_pct: number;
  max_sector_pct: number;
  min_cash_pct: number;
  min_holdings: number;
  max_holdings: number;
}

export interface RiskSummaryResponse {
  max_drawdown_pct: number;
  annualized_vol_pct: number;
  beta_vs_nifty: number;
  hhi_concentration: number;
  diversification_score: number;
  assumptions: string[];
}

export type AgentRole =
  | 'boss'
  | 'research'
  | 'market'
  | 'sentiment'
  | 'shield'
  | 'bull'
  | 'bear'
  | 'neutral'
  | 'judge'
  | 'forecast'
  | 'risk'
  | 'explainer';

export interface ActivityLogItem {
  id: string;
  request_id: string;
  agent: AgentRole;
  action: string;
  model: string;
  tokens_in: number;
  tokens_out: number;
  latency_ms: number;
  cache_hit: boolean;
  status: 'ok' | 'flagged' | 'error';
  summary: string;
  created_at: string;
}

export interface ShieldFlaggedItem {
  id: string;
  kind: 'prompt_injection' | 'fake_claim' | 'coordinated_hype' | 'malicious_doc';
  source: string;
  removed_text: string;
  reason: string;
  severity: 'low' | 'medium' | 'high';
  created_at: string;
}

/* Typed SSE stream event payloads (API.md §SSE formats) */

export type ResearchSseEvent =
  | { event: 'progress'; data: { step: string; label: string; pct: number } }
  | { event: 'claim'; data: { claim: Claim } }
  | { event: 'blocked'; data: { item: string; reason: string } }
  | { event: 'done'; data: { report_id: string; citation_score: number } }
  | { event: 'error'; data: { code: string; message: string } }
  | { event: 'ping'; data: Record<string, never> };

export type DebateSseEvent =
  | { event: 'round'; data: { n: number } }
  | {
      event: 'message';
      data: {
        agent: 'bull' | 'bear' | 'neutral';
        round: number;
        text: string;
        claims: Claim[];
        verified_ratio: number;
      };
    }
  | {
      event: 'verdict';
      data: {
        stance: 'favourable' | 'unfavourable' | 'mixed';
        probability: number;
        for: string[];
        against: string[];
        change_my_mind: string[];
      };
    }
  | { event: 'done'; data: { debate_id: string } }
  | { event: 'error'; data: { code: string; message: string } }
  | { event: 'ping'; data: Record<string, never> };

export type ShockSseEvent =
  | {
      event: 'classified';
      data: {
        type: 'real_macro' | 'unverified_claim' | 'poisoned_document' | 'scenario';
        confidence: number;
      };
    }
  | { event: 'progress'; data: { step: string; label: string } }
  | { event: 'verification'; data: { verdict: string; sources: { title: string; url: string }[] } }
  | { event: 'blocked'; data: { removed_text: string; reason: string } }
  | {
      event: 'diff';
      data: {
        before: Record<string, unknown>;
        after: Record<string, unknown>;
        changes: { item: string; from: string; to: string; why: string }[];
      };
    }
  | { event: 'explanation'; data: { text: string } }
  | { event: 'done'; data: { shock_id: string; state_changed: boolean } }
  | { event: 'error'; data: { code: string; message: string } }
  | { event: 'ping'; data: Record<string, never> };

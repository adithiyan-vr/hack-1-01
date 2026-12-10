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

export type SupportedLanguage = 'en' | 'hi' | 'ml';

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

export interface FinancialStatementRow {
  metric: string;
  latest: string;
  prior: string;
  yoy_change: string;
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
  statements?: FinancialStatementRow[];
}

export interface ResearchSummaryItem {
  id: string;
  ticker: string;
  company_name: string;
  citation_score: number;
  total_claims: number;
  verified_claims: number;
  created_at: string;
}

export interface EvidenceExplorerRow {
  report_id: string;
  ticker: string;
  claim: Claim;
  evidence: Evidence[];
}

/* Debate Room (M1-09) */

export type DebateMode = 'thesis' | 'claim_check';

export interface DebateMessage {
  id: string;
  agent: 'bull' | 'bear' | 'neutral';
  round: number;
  text: string;
  claims: Claim[];
  verified_ratio: number;
  flagged?: boolean;
  created_at: string;
}

export interface DebateVerdict {
  stance: 'favourable' | 'unfavourable' | 'mixed';
  probability: number;
  for: string[];
  against: string[];
  change_my_mind: string[];
  rationale?: string | null;
}

export interface DebateRecord {
  id: string;
  ticker: string;
  mode: DebateMode;
  claim_text?: string | null;
  messages: DebateMessage[];
  verdict: DebateVerdict | null;
  evidence?: Evidence[];
  platforms_checked?: string[];
  created_at: string;
}

/* Forecast Centre (M1-10) */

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

/* Shield & Shock Lab (M1-11) */

export interface ShieldClaimAssessment {
  text: string;
  verdict: 'supported' | 'contradicted' | 'unverified';
  credibility: number;
  sources: { title: string; url: string; domain?: string }[];
}

export interface ShieldAnalysisResponse {
  id?: string;
  event_type: 'real_macro' | 'unverified_claim' | 'poisoned_document' | 'scenario';
  injection: {
    found: boolean;
    spans: string[];
    removed_text: string;
  };
  claims: ShieldClaimAssessment[];
  hype: {
    score: number;
    signals: string[];
  };
  clean_text: string;
  overall_credibility: number;
  summary: string;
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

export type ShockPreset = 'rate_hike' | 'fake_fraud' | 'poisoned_doc';

export interface ShockChangeItem {
  item: string;
  from: string;
  to: string;
  why: string;
}

export interface ShockResultResponse {
  id: string;
  input_type: string;
  input_text: string;
  classification: 'real_macro' | 'unverified_claim' | 'poisoned_document' | 'scenario';
  confidence: number;
  verification: {
    verdict: string;
    sources: { title: string; url: string }[];
  };
  blocked?: {
    removed_text: string;
    reason: string;
  } | null;
  diff: {
    before: Record<string, unknown>;
    after: Record<string, unknown>;
    changes: ShockChangeItem[];
  };
  explanation: string;
  state_changed: boolean;
  created_at: string;
}

/* Portfolio (M1-12) */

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

export interface PaperTrade {
  id: string;
  ticker: string;
  side: 'buy' | 'sell';
  quantity: number;
  price: number;
  source: 'manual' | 'ai';
  created_at: string;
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
  recent_trades?: PaperTrade[];
  meta: DataFreshnessMeta;
}

export interface PortfolioLimits {
  max_stock_pct: number;
  max_sector_pct: number;
  min_cash_pct: number;
  min_holdings: number;
  max_holdings: number;
}

export interface TradeOrderRequest {
  ticker: string;
  side: 'buy' | 'sell';
  quantity: number;
}

export interface ProposedTrade {
  ticker: string;
  name: string;
  sector: string;
  side: 'buy' | 'sell';
  quantity: number;
  estimated_price: number;
  estimated_value: number;
  reason: string;
}

export interface PortfolioAiBuildResponse {
  proposed_trades: ProposedTrade[];
  expected_cash_pct: number;
  expected_holdings_count: number;
  summary: string;
  within_limits: boolean;
}

/* Risk Centre (M1-13) */

export interface RiskCorrelationPair {
  pair: string;
  correlation: number;
}

export interface RiskSummaryResponse {
  max_drawdown_pct: number;
  annualized_vol_pct: number;
  beta_vs_nifty: number;
  hhi_concentration: number;
  diversification_score: number;
  sector_concentrations?: { sector: string; weight_pct: number }[];
  top_correlations?: RiskCorrelationPair[];
  assumptions: string[];
}

export type StressScenarioType = 'market_fall' | 'sector' | 'rate_hike' | 'replay';

export interface RiskStressHoldingImpact {
  ticker: string;
  sector: string;
  current_value: number;
  estimated_change_pct: number;
  estimated_pnl: number;
}

export interface RiskStressResponse {
  scenario_label: string;
  scenario_type: StressScenarioType;
  portfolio_impact_pct: number;
  portfolio_impact_inr: number;
  projected_value_inr: number;
  holdings_impact: RiskStressHoldingImpact[];
  assumptions: string[];
  explanation: string;
}

export interface ReplayPoint {
  date: string;
  portfolio_indexed: number;
  nifty_indexed: number;
}

export interface RiskReplayResponse {
  scenario: string;
  title: string;
  period: string;
  portfolio_drawdown_pct: number;
  nifty_drawdown_pct: number;
  worst_day_pct: number;
  series: ReplayPoint[];
  assumptions: string[];
  summary: string;
}

/* Explainer & Glossary (M1-14) */

export interface ExplainResponse {
  original_text: string;
  explained_text: string;
  language: SupportedLanguage;
  level: 'new';
  preserved_numbers: string[];
  cached?: boolean;
}

export interface GlossaryEntry {
  term: string;
  lang: SupportedLanguage;
  definition: string;
}

/* Activity Feed */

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
        changes: ShockChangeItem[];
      };
    }
  | { event: 'explanation'; data: { text: string } }
  | { event: 'done'; data: { shock_id: string; state_changed: boolean } }
  | { event: 'error'; data: { code: string; message: string } }
  | { event: 'ping'; data: Record<string, never> };

import {
  ActivityLogItem,
  ApiError,
  ApiErrorEnvelope,
  CompanySearchItem,
  DebateMode,
  DebateRecord,
  EvidenceExplorerRow,
  ExplainResponse,
  FinancialStatementRow,
  Forecast,
  ForecastMetricsResponse,
  GlossaryEntry,
  HealthResponse,
  HistoryResponse,
  MarketIndicesResponse,
  MarketMoversResponse,
  MarketNewsResponse,
  MarketStatusResponse,
  PortfolioAiBuildResponse,
  PortfolioLimits,
  PortfolioResponse,
  QuoteResponse,
  ResearchReportResponse,
  ResearchSummaryItem,
  RiskReplayResponse,
  RiskStressResponse,
  RiskSummaryResponse,
  ShieldAnalysisResponse,
  ShieldFlaggedItem,
  ShockResultResponse,
  SupportedLanguage,
  TradeOrderRequest,
  WatchlistItem,
} from '@/types/api';
import {
  buildMockAiPortfolioProposal,
  createMockDebate,
  DEFAULT_PORTFOLIO_LIMITS,
  executeMockTrade,
  getMockDebates,
  getMockFlaggedItems,
  getMockPortfolio,
  getMockPriceForTicker,
  lookupMockGlossary,
  runMockExplain,
  runMockShieldAnalysis,
  runMockShock,
  runMockStressTest,
} from '@/lib/mockEngine';

import activityMock from '@/mocks/activity.json';
import companiesMock from '@/mocks/companies.json';
import forecastsMock from '@/mocks/forecasts.json';
import indicesMock from '@/mocks/indices.json';
import marketStatusMock from '@/mocks/marketStatus.json';
import moversMock from '@/mocks/movers.json';
import newsMock from '@/mocks/news.json';
import phase2Mocks from '@/mocks/phase2Mocks.json';
import researchReportMock from '@/mocks/researchReport.json';

const rawUseMocks = import.meta.env.VITE_USE_MOCKS;
const rawBaseUrl = (import.meta.env.VITE_API_BASE_URL || '').trim().replace(/\/+$/, '');

export const IS_MOCK_MODE: boolean =
  rawUseMocks === 'true' || (rawUseMocks !== 'false' && rawBaseUrl.length === 0);

const MODE_OVERRIDE_KEY = 'signaldesk_use_mocks_override';

export function shouldUseMocks(): boolean {
  if (typeof window !== 'undefined') {
    const override = localStorage.getItem(MODE_OVERRIDE_KEY);
    if (override === 'true') return true;
    if (override === 'false') return false;
  }
  return IS_MOCK_MODE;
}

export function setMockModeOverride(useMocks: boolean | null): void {
  if (typeof window === 'undefined') return;
  if (useMocks === null) {
    localStorage.removeItem(MODE_OVERRIDE_KEY);
  } else {
    localStorage.setItem(MODE_OVERRIDE_KEY, String(useMocks));
  }
}

export const API_V1_BASE =
  rawBaseUrl.length > 0
    ? `${rawBaseUrl}/api/v1`
    : import.meta.env.DEV
      ? '/api/v1'
      : 'http://localhost:8000/api/v1';

type TokenGetter = () => Promise<string | null> | string | null;

let tokenGetter: TokenGetter | null = null;

export function registerAuthTokenGetter(getter: TokenGetter | null): void {
  tokenGetter = getter;
}

export async function getAccessToken(): Promise<string | null> {
  if (!tokenGetter) return null;
  return await tokenGetter();
}

function mockDelay<T>(data: T, ms = 120): Promise<T> {
  return new Promise((resolve) => {
    setTimeout(() => resolve(structuredClone(data)), ms);
  });
}

async function request<T>(
  path: string,
  options: RequestInit & { auth?: boolean } = {}
): Promise<T> {
  const { auth = true, headers, ...rest } = options;
  const reqHeaders = new Headers(headers);
  if (!reqHeaders.has('Content-Type') && !(rest.body instanceof FormData)) {
    reqHeaders.set('Content-Type', 'application/json');
  }

  if (auth) {
    const token = await getAccessToken();
    if (token) {
      reqHeaders.set('Authorization', `Bearer ${token}`);
    }
  }

  let response: Response;
  try {
    response = await fetch(`${API_V1_BASE}${path}`, {
      ...rest,
      headers: reqHeaders,
    });
  } catch {
    throw new ApiError(
      `Cannot reach backend API at ${API_V1_BASE}. Make sure the FastAPI server is running on port 8000 or switch back to "Mocks On" in the top bar.`,
      0,
      'UPSTREAM_UNAVAILABLE'
    );
  }

  if (!response.ok) {
    let envelope: ApiErrorEnvelope | null = null;
    try {
      envelope = (await response.json()) as ApiErrorEnvelope;
    } catch {
      envelope = null;
    }

    if (envelope?.error) {
      throw new ApiError(
        envelope.error.message,
        response.status,
        envelope.error.code,
        envelope.error.details ?? {},
        envelope.error.request_id
      );
    }

    throw new ApiError(
      response.statusText || `Request failed with status ${response.status}`,
      response.status
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

/* Mock watchlist & forecasts store for Phase 1/2 mock sessions */
let mockWatchlist: WatchlistItem[] = [
  { ticker: 'RELIANCE.NS', name: 'Reliance Industries', sector: 'Energy', added_at: '2026-12-08T10:00:00Z' },
  { ticker: 'HDFCBANK.NS', name: 'HDFC Bank', sector: 'Financials', added_at: '2026-12-08T10:05:00Z' },
  { ticker: 'INFY.NS', name: 'Infosys', sector: 'IT', added_at: '2026-12-08T10:12:00Z' },
];

let mockForecastsList: Forecast[] = structuredClone(forecastsMock.forecasts) as Forecast[];
let mockReportsList: ResearchReportResponse[] = [
  structuredClone(researchReportMock) as ResearchReportResponse,
];

function buildMockReportForTicker(ticker: string): ResearchReportResponse {
  const norm = ticker.trim().toUpperCase();
  const existing = mockReportsList.find((r) => r.ticker.toUpperCase() === norm);
  if (existing) return existing;

  const comp = (companiesMock as CompanySearchItem[]).find(
    (c) => c.ticker.toUpperCase() === norm
  );
  const companyName = comp?.name ?? norm;
  const statementsMap = phase2Mocks.statements as Record<string, FinancialStatementRow[]>;
  const statements = statementsMap[norm] ?? [
    { metric: 'Revenue (TTM)', latest: '₹48,200 Cr', prior: '₹44,610 Cr', yoy_change: '+8.0%' },
    { metric: 'Net Profit (TTM)', latest: '₹6,410 Cr', prior: '₹5,910 Cr', yoy_change: '+8.5%' },
    { metric: 'Operating Margin', latest: '17.6%', prior: '17.1%', yoy_change: '+50 bps' },
  ];

  const base = structuredClone(researchReportMock) as ResearchReportResponse;
  return {
    ...base,
    id: `rep-${norm.replace(/[^a-z0-9]/gi, '').toLowerCase()}-${Date.now()}`,
    ticker: norm,
    company_name: companyName,
    created_at: new Date().toISOString(),
    statements,
    sections: {
      ...base.sections,
      overview: [
        {
          text: `${companyName} (${norm}) operates in the ${comp?.sector ?? 'NIFTY 50'} sector with verified quarterly disclosures.`,
          claim_ids: ['clm-1'],
        },
      ],
    },
  };
}

export const api = {
  async health(): Promise<HealthResponse> {
    if (shouldUseMocks()) {
      return mockDelay({
        status: 'ok',
        version: '0.2.0-mock',
        timestamp: new Date().toISOString(),
      });
    }
    return request<HealthResponse>('/health', { auth: false });
  },

  async getMarketStatus(): Promise<MarketStatusResponse> {
    if (shouldUseMocks()) {
      return mockDelay(marketStatusMock as MarketStatusResponse);
    }
    return request<MarketStatusResponse>('/market/status', { auth: false });
  },

  async getMarketIndices(): Promise<MarketIndicesResponse> {
    if (shouldUseMocks()) {
      return mockDelay(indicesMock as MarketIndicesResponse);
    }
    return request<MarketIndicesResponse>('/market/indices', { auth: false });
  },

  async getMarketMovers(): Promise<MarketMoversResponse> {
    if (shouldUseMocks()) {
      return mockDelay(moversMock as MarketMoversResponse);
    }
    return request<MarketMoversResponse>('/market/movers', { auth: false });
  },

  async getMarketNews(limit = 6): Promise<MarketNewsResponse> {
    if (shouldUseMocks()) {
      const payload = newsMock as MarketNewsResponse;
      return mockDelay({
        ...payload,
        items: payload.items.slice(0, limit),
      });
    }
    return request<MarketNewsResponse>(`/market/news?limit=${limit}`, { auth: false });
  },

  async getQuote(ticker: string): Promise<QuoteResponse> {
    if (shouldUseMocks()) {
      const info = getMockPriceForTicker(ticker);
      return mockDelay({
        ticker: ticker.toUpperCase(),
        name: info.name,
        sector: info.sector,
        price: info.price,
        change: Number((info.price * 0.012).toFixed(2)),
        change_pct: 1.24,
        day_high: Number((info.price * 1.015).toFixed(2)),
        day_low: Number((info.price * 0.985).toFixed(2)),
        volume: 3250000,
        pe_ratio: 24.6,
        market_cap_cr: 198420,
        meta: (indicesMock as MarketIndicesResponse).meta,
      });
    }
    return request<QuoteResponse>(`/market/quote/${encodeURIComponent(ticker)}`, { auth: false });
  },

  async getHistory(ticker: string, range = '1y'): Promise<HistoryResponse> {
    if (shouldUseMocks()) {
      const indexSeries = (indicesMock as MarketIndicesResponse).indices[0].series;
      const baseQuote = getMockPriceForTicker(ticker).price;
      const scale = baseQuote / 1650;
      return mockDelay({
        ticker: ticker.toUpperCase(),
        range,
        bars: indexSeries.map((pt, idx) => {
          const close = Number(((pt.value / 15) * scale + (idx % 3)).toFixed(2));
          return {
            date: pt.date,
            open: Number((close * 0.994).toFixed(2)),
            high: Number((close * 1.012).toFixed(2)),
            low: Number((close * 0.988).toFixed(2)),
            close,
            volume: 2400000 + (idx % 5) * 320000,
          };
        }),
        meta: (indicesMock as MarketIndicesResponse).meta,
      });
    }
    return request<HistoryResponse>(
      `/market/history/${encodeURIComponent(ticker)}?range=${encodeURIComponent(range)}`,
      { auth: false }
    );
  },

  async searchCompanies(query: string): Promise<CompanySearchItem[]> {
    if (shouldUseMocks()) {
      const q = query.trim().toLowerCase();
      const companies = companiesMock as CompanySearchItem[];
      if (!q) return mockDelay(companies.slice(0, 10), 60);
      const filtered = companies.filter(
        (c) =>
          c.ticker.toLowerCase().includes(q) ||
          c.name.toLowerCase().includes(q) ||
          c.sector.toLowerCase().includes(q) ||
          (c.alias_code && c.alias_code.toLowerCase().includes(q))
      );
      return mockDelay(filtered.slice(0, 10), 60);
    }
    return request<CompanySearchItem[]>(
      `/companies/search?q=${encodeURIComponent(query)}`,
      { auth: false }
    );
  },

  async getWatchlist(): Promise<WatchlistItem[]> {
    if (shouldUseMocks()) {
      return mockDelay(mockWatchlist);
    }
    return request<WatchlistItem[]>('/watchlist');
  },

  async addToWatchlist(ticker: string): Promise<WatchlistItem> {
    if (shouldUseMocks()) {
      const info = getMockPriceForTicker(ticker);
      const item: WatchlistItem = {
        ticker: ticker.toUpperCase(),
        name: info.name,
        sector: info.sector,
        added_at: new Date().toISOString(),
      };
      mockWatchlist = [item, ...mockWatchlist.filter((w) => w.ticker !== item.ticker)];
      return mockDelay(item);
    }
    return request<WatchlistItem>('/watchlist', {
      method: 'POST',
      body: JSON.stringify({ ticker }),
    });
  },

  async removeFromWatchlist(ticker: string): Promise<void> {
    if (shouldUseMocks()) {
      mockWatchlist = mockWatchlist.filter((w) => w.ticker.toUpperCase() !== ticker.toUpperCase());
      return mockDelay(undefined);
    }
    return request<void>(`/watchlist/${encodeURIComponent(ticker)}`, { method: 'DELETE' });
  },

  async listResearchReports(ticker?: string): Promise<ResearchSummaryItem[]> {
    if (shouldUseMocks()) {
      const filtered = ticker
        ? mockReportsList.filter((r) => r.ticker.toUpperCase() === ticker.toUpperCase())
        : mockReportsList;
      return mockDelay(
        filtered.map((r) => ({
          id: r.id,
          ticker: r.ticker,
          company_name: r.company_name,
          citation_score: r.citation_score,
          total_claims: r.total_claims,
          verified_claims: r.verified_claims,
          created_at: r.created_at,
        }))
      );
    }
    const qs = ticker ? `?ticker=${encodeURIComponent(ticker)}` : '';
    return request<ResearchSummaryItem[]>(`/research${qs}`);
  },

  async getResearchReport(reportId: string): Promise<ResearchReportResponse> {
    if (shouldUseMocks()) {
      const found = mockReportsList.find((r) => r.id === reportId) ?? mockReportsList[0];
      const statementsMap = phase2Mocks.statements as Record<string, FinancialStatementRow[]>;
      return mockDelay({
        ...found,
        statements: statementsMap[found.ticker] ?? statementsMap['RELIANCE.NS'],
      });
    }
    return request<ResearchReportResponse>(`/research/${encodeURIComponent(reportId)}`);
  },

  ensureMockReportForTicker(ticker: string): ResearchReportResponse {
    const rep = buildMockReportForTicker(ticker);
    if (!mockReportsList.some((r) => r.id === rep.id)) {
      mockReportsList = [rep, ...mockReportsList];
    }
    return rep;
  },

  async getEvidenceClaims(params?: {
    reportId?: string;
    status?: 'verified' | 'unverified';
  }): Promise<EvidenceExplorerRow[]> {
    if (shouldUseMocks()) {
      const rows: EvidenceExplorerRow[] = [];
      for (const report of mockReportsList) {
        if (params?.reportId && report.id !== params.reportId) continue;
        for (const claim of report.claims) {
          if (params?.status && claim.status !== params.status) continue;
          const ev = report.evidence.filter((e) => claim.evidence_ids.includes(e.id));
          rows.push({
            report_id: report.id,
            ticker: report.ticker,
            claim,
            evidence: ev,
          });
        }
      }
      return mockDelay(rows);
    }
    const qs = new URLSearchParams();
    if (params?.reportId) qs.set('report_id', params.reportId);
    if (params?.status) qs.set('status', params.status);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return request<EvidenceExplorerRow[]>(`/evidence/claims${suffix}`);
  },

  async createDebate(payload: {
    ticker: string;
    mode: DebateMode;
    claim_text?: string;
  }): Promise<{ debate_id: string }> {
    if (shouldUseMocks()) {
      const rec = createMockDebate(payload.ticker, payload.mode, payload.claim_text);
      return mockDelay({ debate_id: rec.id });
    }
    return request<{ debate_id: string }>('/debates', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async listDebates(): Promise<DebateRecord[]> {
    if (shouldUseMocks()) {
      return mockDelay(getMockDebates());
    }
    return request<DebateRecord[]>('/debates');
  },

  async getDebate(id: string): Promise<DebateRecord> {
    if (shouldUseMocks()) {
      const found = getMockDebates().find((d) => d.id === id);
      if (!found) {
        throw new ApiError('Debate not found', 404, 'NOT_FOUND');
      }
      return mockDelay(found);
    }
    return request<DebateRecord>(`/debates/${encodeURIComponent(id)}`);
  },

  async getForecasts(params?: {
    ticker?: string;
    kind?: 'live' | 'backtest';
  }): Promise<Forecast[]> {
    if (shouldUseMocks()) {
      let list = [...mockForecastsList];
      if (params?.ticker) {
        list = list.filter((f) => f.ticker.toUpperCase() === params.ticker!.toUpperCase());
      }
      if (params?.kind) {
        list = list.filter((f) => f.kind === params.kind);
      }
      return mockDelay(list);
    }
    const qs = new URLSearchParams();
    if (params?.ticker) qs.set('ticker', params.ticker);
    if (params?.kind) qs.set('kind', params.kind);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return request<Forecast[]>(`/forecasts${suffix}`);
  },

  async generateForecast(ticker: string): Promise<Forecast> {
    if (shouldUseMocks()) {
      const norm = ticker.trim().toUpperCase();
      const baseP = Number((0.46 + ((norm.charCodeAt(0) % 18) / 100)).toFixed(2));
      const adj = (norm.charCodeAt(1) % 7) - 2;
      const finalP = Math.min(0.95, Math.max(0.05, Number((baseP + adj / 100).toFixed(2))));
      const now = new Date();
      const resolves = new Date(now.getTime() + 28 * 86400 * 1000);
      const created: Forecast = {
        id: `fc-${Date.now()}`,
        ticker: norm,
        kind: 'live',
        horizon_days: 20,
        probability: finalP,
        baseline_probability: baseP,
        llm_adjustment_pp: adj,
        adjustment_reason: `Bounded ${adj >= 0 ? '+' : ''}${adj} pp adjustment from verified momentum and Shield status.`,
        confidence: Math.abs(finalP - 0.5) >= 0.14 ? 'high' : 'medium',
        status: 'awaiting_outcome',
        made_at: now.toISOString(),
        resolves_at: resolves.toISOString(),
        actual_outperformed: null,
      };
      mockForecastsList = [created, ...mockForecastsList];
      return mockDelay(created, 240);
    }
    return request<Forecast>(`/forecasts/${encodeURIComponent(ticker)}/generate`, {
      method: 'POST',
    });
  },

  async getForecastMetrics(): Promise<ForecastMetricsResponse> {
    if (shouldUseMocks()) {
      return mockDelay(forecastsMock.metrics as ForecastMetricsResponse);
    }
    return request<ForecastMetricsResponse>('/forecasts/metrics');
  },

  async analyzeShield(payload: { text?: string; url?: string }): Promise<ShieldAnalysisResponse> {
    if (shouldUseMocks()) {
      const content = payload.text || `URL submission: ${payload.url || ''}`;
      return mockDelay(runMockShieldAnalysis(content, payload.url || 'Text input'), 220);
    }
    return request<ShieldAnalysisResponse>('/shield/analyze', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async analyzeShieldFile(file: File): Promise<ShieldAnalysisResponse> {
    if (shouldUseMocks()) {
      const text = await file.text().catch(() => '');
      return mockDelay(runMockShieldAnalysis(text, file.name), 260);
    }
    const formData = new FormData();
    formData.append('file', file);
    return request<ShieldAnalysisResponse>('/shield/analyze-file', {
      method: 'POST',
      body: formData,
    });
  },

  async getShieldFlagged(): Promise<ShieldFlaggedItem[]> {
    if (shouldUseMocks()) {
      return mockDelay(getMockFlaggedItems());
    }
    return request<ShieldFlaggedItem[]>('/shield/flagged');
  },

  async getShock(id: string): Promise<ShockResultResponse> {
    if (shouldUseMocks()) {
      return mockDelay(runMockShock({ text: id }));
    }
    return request<ShockResultResponse>(`/shock/${encodeURIComponent(id)}`);
  },

  async getPortfolio(): Promise<PortfolioResponse> {
    if (shouldUseMocks()) {
      return mockDelay(getMockPortfolio());
    }
    return request<PortfolioResponse>('/portfolio');
  },

  async getPortfolioLimits(): Promise<PortfolioLimits> {
    if (shouldUseMocks()) {
      return mockDelay(DEFAULT_PORTFOLIO_LIMITS);
    }
    return request<PortfolioLimits>('/portfolio/limits');
  },

  async placeTrade(order: TradeOrderRequest): Promise<PortfolioResponse> {
    if (shouldUseMocks()) {
      return mockDelay(executeMockTrade(order), 160);
    }
    return request<PortfolioResponse>('/portfolio/trades', {
      method: 'POST',
      body: JSON.stringify(order),
    });
  },

  async buildAiPortfolio(): Promise<PortfolioAiBuildResponse> {
    if (shouldUseMocks()) {
      return mockDelay(buildMockAiPortfolioProposal(), 220);
    }
    return request<PortfolioAiBuildResponse>('/portfolio/ai-build', {
      method: 'POST',
    });
  },

  async getRiskSummary(): Promise<RiskSummaryResponse> {
    if (shouldUseMocks()) {
      const portfolio = getMockPortfolio();
      const weights = portfolio.holdings.map((h) => h.weight_pct / 100);
      const hhi = Number(weights.reduce((acc, w) => acc + w * w, 0).toFixed(3));
      const divScore = Math.max(0, Math.min(100, Math.round((1 - hhi) * 100)));
      return mockDelay({
        max_drawdown_pct: -8.4,
        annualized_vol_pct: 14.2,
        beta_vs_nifty: 0.94,
        hhi_concentration: hhi || 0.149,
        diversification_score: divScore || 81,
        sector_concentrations: portfolio.sector_allocation
          .filter((s) => s.sector !== 'Cash')
          .map((s) => ({ sector: s.sector, weight_pct: s.weight_pct })),
        top_correlations: [
          { pair: 'INFY.NS ↔ TCS.NS', correlation: 0.78 },
          { pair: 'HDFCBANK.NS ↔ ICICIBANK.NS', correlation: 0.74 },
          { pair: 'ITC.NS ↔ INFY.NS', correlation: 0.21 },
        ],
        assumptions: [
          '1-year daily returns vs ^NSEI',
          'Equal-day return covariance window without intraday leverage',
        ],
      });
    }
    return request<RiskSummaryResponse>('/risk/summary');
  },

  async runStressTest(payload: {
    scenario_text?: string;
    scenario?: { type: 'market_fall' | 'sector' | 'rate_hike'; params: Record<string, unknown> };
  }): Promise<RiskStressResponse> {
    if (shouldUseMocks()) {
      return mockDelay(runMockStressTest(payload), 200);
    }
    return request<RiskStressResponse>('/risk/stress', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async getRiskReplay(scenario = 'covid_2020'): Promise<RiskReplayResponse> {
    if (shouldUseMocks()) {
      return mockDelay(phase2Mocks.replay_covid_2020 as RiskReplayResponse);
    }
    return request<RiskReplayResponse>(`/risk/replay/${encodeURIComponent(scenario)}`);
  },

  async explainText(payload: {
    text: string;
    language: SupportedLanguage;
    level?: 'new';
  }): Promise<ExplainResponse> {
    if (shouldUseMocks()) {
      return mockDelay(runMockExplain(payload.text, payload.language), 140);
    }
    return request<ExplainResponse>('/explain', {
      method: 'POST',
      body: JSON.stringify({ ...payload, level: payload.level ?? 'new' }),
    });
  },

  async explainBatch(texts: string[], language: SupportedLanguage): Promise<string[]> {
    if (language === 'en' || texts.length === 0) {
      return texts;
    }
    if (shouldUseMocks()) {
      return mockDelay(
        texts.map((txt) => runMockExplain(txt, language, { rawOnly: true }).explained_text),
        90
      );
    }
    const res = await request<{ language: SupportedLanguage; translations: string[] }>(
      '/explain/batch',
      {
        method: 'POST',
        body: JSON.stringify({ texts, language, level: 'new' }),
      }
    );
    return res.translations;
  },

  async getGlossaryTerm(term: string, lang: SupportedLanguage): Promise<GlossaryEntry> {
    if (shouldUseMocks()) {
      return mockDelay(lookupMockGlossary(term, lang), 70);
    }
    return request<GlossaryEntry>(
      `/glossary/${encodeURIComponent(term)}?lang=${encodeURIComponent(lang)}`
    );
  },

  async getActivity(limit = 10): Promise<ActivityLogItem[]> {
    if (shouldUseMocks()) {
      return mockDelay((activityMock as ActivityLogItem[]).slice(0, limit));
    }
    return request<ActivityLogItem[]>(`/activity?limit=${limit}`);
  },
};

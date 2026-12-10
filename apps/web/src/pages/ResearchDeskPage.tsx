import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  BookmarkCheck,
  BookmarkPlus,
  CheckCircle2,
  ExternalLink,
  FileCheck2,
  Play,
  ShieldAlert,
  Square,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  AgentAvatar,
  Badge,
  Card,
  ChartCard,
  CitationChip,
  DisclaimerBanner,
  EmptyState,
  ErrorState,
  ExplainerPanel,
  GlossaryTerm,
  SkeletonCard,
  SkeletonTile,
  StatTile,
} from '@/components/ui';
import { useSseStream } from '@/hooks/useSseStream';
import { api } from '@/lib/api';
import { formatIndianNumber, formatInr, formatIstTime, formatSignedPct } from '@/lib/format';
import { useT, useTranslatedMap } from '@/lib/i18n';
import { getChartPalette } from '@/lib/tokens';
import {
  HistoryResponse,
  NewsItem,
  QuoteResponse,
  ReportBullet,
  ResearchReportResponse,
  ResearchSummaryItem,
  WatchlistItem,
} from '@/types/api';

const SECTION_LABELS: Array<{ key: keyof ResearchReportResponse['sections']; title: string }> = [
  { key: 'overview', title: 'Overview' },
  { key: 'financials', title: 'Financial Performance' },
  { key: 'strengths', title: 'Strengths' },
  { key: 'weaknesses', title: 'Weaknesses' },
  { key: 'opportunities', title: 'Opportunities' },
  { key: 'risks', title: 'Risks' },
];

export const ResearchDeskPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const ticker = (searchParams.get('ticker') || 'RELIANCE.NS').toUpperCase();
  const palette = getChartPalette();

  const [range, setRange] = useState<'1mo' | '3mo' | '6mo' | '1y'>('3mo');
  const [quote, setQuote] = useState<QuoteResponse | null>(null);
  const [history, setHistory] = useState<HistoryResponse | null>(null);
  const [news, setNews] = useState<NewsItem[]>([]);
  const [reports, setReports] = useState<ResearchSummaryItem[]>([]);
  const [activeReport, setActiveReport] = useState<ResearchReportResponse | null>(null);
  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [marketLoading, setMarketLoading] = useState(true);
  const [reportLoading, setReportLoading] = useState(true);
  const [marketError, setMarketError] = useState<string | null>(null);
  const [reportError, setReportError] = useState<string | null>(null);

  const loadMarketData = useCallback(async () => {
    setMarketLoading(true);
    setMarketError(null);
    try {
      const [qRes, hRes, nRes, wRes] = await Promise.all([
        api.getQuote(ticker),
        api.getHistory(ticker, range),
        api.getMarketNews(8),
        api.getWatchlist().catch(() => []),
      ]);
      setQuote(qRes);
      setHistory(hRes);
      const tickerNews = nRes.items.filter(
        (n) => !n.ticker || n.ticker.toUpperCase() === ticker
      );
      setNews(tickerNews.length > 0 ? tickerNews : nRes.items.slice(0, 4));
      setWatchlist(wRes);
    } catch (err) {
      setMarketError(err instanceof Error ? err.message : 'Unable to load quote and history.');
    } finally {
      setMarketLoading(false);
    }
  }, [range, ticker]);

  const loadReports = useCallback(
    async (preferredReportId?: string) => {
      setReportLoading(true);
      setReportError(null);
      try {
        const list = await api.listResearchReports(ticker);
        setReports(list);
        const targetId = preferredReportId || list[0]?.id;
        if (targetId) {
          const full = await api.getResearchReport(targetId);
          setActiveReport(full);
        } else {
          setActiveReport(null);
        }
      } catch (err) {
        setReportError(err instanceof Error ? err.message : 'Unable to load research reports.');
      } finally {
        setReportLoading(false);
      }
    },
    [ticker]
  );

  useEffect(() => {
    void loadMarketData();
  }, [loadMarketData]);

  useEffect(() => {
    void loadReports();
  }, [loadReports]);

  const { status: sseStatus, events, isStreaming, error: sseError, start, stop } = useSseStream({
    onEvent: (evt) => {
      if (evt.event === 'error') {
        const payload = (evt.data || {}) as { message?: string };
        setReportError(payload.message || 'Unable to generate research report.');
        return;
      }
      if (evt.event === 'done') {
        const payload = evt.data as {
          report_id?: string;
          report?: ResearchReportResponse;
        };
        if (payload.report) {
          setActiveReport(payload.report);
          setReportLoading(false);
          setReportError(null);
          const summary: ResearchSummaryItem = {
            id: payload.report.id,
            ticker: payload.report.ticker,
            company_name: payload.report.company_name,
            citation_score: payload.report.citation_score,
            total_claims: payload.report.total_claims,
            verified_claims: payload.report.verified_claims,
            created_at: payload.report.created_at,
          };
          setReports((prev) => [summary, ...prev.filter((r) => r.id !== summary.id)]);
        } else if (payload.report_id) {
          void loadReports(payload.report_id);
        }
      }
    },
  });

  const handleRunResearch = () => {
    setReportError(null);
    start({
      path: `/research/${encodeURIComponent(ticker)}`,
      method: 'POST',
      mockKind: 'research',
    });
  };

  const isWatched = watchlist.some((w) => w.ticker.toUpperCase() === ticker);

  const handleToggleWatchlist = async () => {
    try {
      if (isWatched) {
        await api.removeFromWatchlist(ticker);
        setWatchlist((prev) => prev.filter((w) => w.ticker.toUpperCase() !== ticker));
      } else {
        const added = await api.addToWatchlist(ticker);
        setWatchlist((prev) => [added, ...prev]);
      }
    } catch {
      // ignore transient toggle failures in mock/offline transitions
    }
  };

  const latestProgress = useMemo(() => {
    const progressEvents = events.filter((e) => e.event === 'progress');
    if (progressEvents.length === 0) return null;
    return progressEvents[progressEvents.length - 1].data as {
      step: string;
      label: string;
      pct: number;
    };
  }, [events]);

  const blockedNotices = useMemo(
    () =>
      events
        .filter((e) => e.event === 'blocked')
        .map((e) => e.data as { item: string; reason: string }),
    [events]
  );

  const reportSummaryText = useMemo(() => {
    if (!activeReport) return '';
    return Object.values(activeReport.sections)
      .flat()
      .map((b) => b.text)
      .slice(0, 4)
      .join(' ');
  }, [activeReport]);

  const unverifiedClaimIds = useMemo(() => {
    if (!activeReport) return new Set<string>();
    return new Set(activeReport.claims.filter((c) => c.status === 'unverified').map((c) => c.id));
  }, [activeReport]);

  const { t } = useT();
  const { tr } = useTranslatedMap([
    ...news.map((n) => n.title),
    ...(activeReport
      ? Object.values(activeReport.sections)
          .flat()
          .map((b) => b.text)
      : []),
  ]);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-accent">
            {t('research.eyebrow')}
          </p>
          <h1 className="mt-1 font-display text-3xl tracking-tight text-ink sm:text-4xl">
            {quote?.name || ticker} ({ticker})
          </h1>
          <p className="mt-1 text-xs text-muted">
            {quote ? `${quote.sector} · Source: ${quote.meta.source} · ${formatIstTime(quote.meta.as_of)}` : 'Search above by company name, ticker, or alias (e.g. Company A17)'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void handleToggleWatchlist()}
            className={`inline-flex items-center gap-1.5 rounded-full border px-3.5 py-2 text-xs font-medium transition ${
              isWatched
                ? 'border-pastel-mint-border bg-pastel-mint text-pastel-mint-text'
                : 'border-border bg-surface text-ink hover:bg-cream-deep'
            }`}
          >
            {isWatched ? (
              <BookmarkCheck className="h-3.5 w-3.5" aria-hidden />
            ) : (
              <BookmarkPlus className="h-3.5 w-3.5" aria-hidden />
            )}
            <span>{isWatched ? 'In Watchlist' : 'Watchlist'}</span>
          </button>

          {isStreaming ? (
            <button
              type="button"
              onClick={stop}
              className="inline-flex items-center gap-1.5 rounded-full border border-pastel-rose-border bg-pastel-rose px-4 py-2 text-xs font-semibold text-pastel-rose-text"
            >
              <Square className="h-3.5 w-3.5" aria-hidden />
              <span>{t('research.stopStream')}</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={handleRunResearch}
              className="inline-flex items-center gap-1.5 rounded-full bg-forest px-4 py-2 text-xs font-semibold text-white transition hover:bg-forest-hover"
            >
              <Play className="h-3.5 w-3.5" aria-hidden />
              <span>{t('research.runStream')}</span>
            </button>
          )}
        </div>
      </div>

      <DisclaimerBanner compact />

      {/* Quick Ticker Switcher for Top Stocks & Alias Demo */}
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium text-muted">Quick focus:</span>
        {['RELIANCE.NS', 'HDFCBANK.NS', 'INFY.NS', 'WIPRO.NS', 'LT.NS'].map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setSearchParams({ ticker: t })}
            className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
              ticker === t
                ? 'border-forest bg-forest text-white'
                : 'border-border bg-surface text-ink hover:bg-cream-deep'
            }`}
          >
            {t.replace('.NS', '')}
          </button>
        ))}
      </div>

      {marketError && <ErrorState message={marketError} onRetry={() => void loadMarketData()} />}

      {/* Quote Summary Row */}
      {marketLoading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <SkeletonTile />
          <SkeletonTile />
          <SkeletonTile />
          <SkeletonTile />
        </div>
      ) : (
        quote && (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatTile
              label="Last Traded Price"
              value={formatInr(quote.price, 2)}
              delta={`${quote.change >= 0 ? '+' : ''}${formatIndianNumber(quote.change)} (${formatSignedPct(
                quote.change_pct
              )})`}
              deltaPct={quote.change_pct}
              subtitle={`Day range: ${formatInr(quote.day_low)} – ${formatInr(quote.day_high)}`}
              badge={<Badge variant={quote.meta.cached ? 'cached' : 'live'} />}
            />
            <StatTile
              label="Trading Volume"
              value={formatIndianNumber(quote.volume, 0)}
              subtitle="NSE equity volume"
            />
            <StatTile
              label="Valuation"
              value={quote.pe_ratio ? `${quote.pe_ratio.toFixed(1)}x` : 'N/A'}
              subtitle={
                quote.market_cap_cr
                  ? `Mkt Cap: ₹${formatIndianNumber(quote.market_cap_cr, 0)} Cr`
                  : 'Price-to-earnings'
              }
            />
            <StatTile
              label="Citation Score"
              value={activeReport ? `${activeReport.citation_score.toFixed(1)}%` : '--'}
              delta={
                activeReport
                  ? `${activeReport.verified_claims}/${activeReport.total_claims} verified`
                  : undefined
              }
              deltaPct={activeReport ? (activeReport.citation_score >= 95 ? 1 : 0) : undefined}
              subtitle="Verified claims vs total extracted"
              badge={
                activeReport ? (
                  <Badge variant={activeReport.citation_score >= 80 ? 'verified' : 'unverified'} />
                ) : undefined
              }
            />
          </div>
        )
      )}

      {/* Live SSE Progress */}
      {(events.length > 0 || sseError) && (
        <Card
          tone="mint"
          title="Research Pipeline Stream"
          subtitle={`SSE status: ${sseStatus}`}
          action={<AgentAvatar agent="boss" showLabel active={isStreaming} />}
        >
          {sseError && <ErrorState message={sseError} />}
          {latestProgress && (
            <div className="mb-3 space-y-1.5">
              <div className="flex items-center justify-between text-xs font-medium text-ink">
                <span>
                  {sseStatus === 'completed'
                    ? 'Verified Research Report Ready'
                    : latestProgress.label}
                </span>
                <span className="tabular-nums">
                  {sseStatus === 'completed' ? 100 : latestProgress.pct}%
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-surface">
                <div
                  className="h-full rounded-full bg-forest transition-all"
                  style={{
                    width: `${
                      sseStatus === 'completed'
                        ? 100
                        : Math.min(100, Math.max(5, latestProgress.pct))
                    }%`,
                  }}
                />
              </div>
            </div>
          )}
          {sseStatus === 'completed' && activeReport && (
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-pastel-mint-border bg-surface px-3 py-2 text-xs text-ink">
              <span className="inline-flex items-center gap-1.5 font-medium text-pastel-mint-text">
                <CheckCircle2 className="h-4 w-4 text-forest" aria-hidden />
                Final report for {activeReport.ticker} generated ({activeReport.citation_score.toFixed(1)}% citation score).
              </span>
              <a
                href="#verified-research-report"
                className="font-semibold text-forest underline underline-offset-2"
              >
                Jump to Final Report ↓
              </a>
            </div>
          )}
          {blockedNotices.length > 0 && (
            <div className="mt-2 space-y-1.5">
              {blockedNotices.map((b, idx) => (
                <div
                  key={idx}
                  className="flex items-start gap-2 rounded-xl border border-pastel-rose-border bg-pastel-rose/70 px-3 py-2 text-xs text-pastel-rose-text"
                >
                  <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
                  <div>
                    <span className="font-semibold">Shield Blocked: </span>
                    <span>{b.item} — {b.reason}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      {/* Charts: Price History & Volume */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <ChartCard
            title="Price History"
            subtitle={`Closing trend (${range})`}
            loading={marketLoading}
            empty={!marketLoading && (!history || history.bars.length === 0)}
            error={marketError}
            onRetry={() => void loadMarketData()}
            heightClass="h-64"
            action={
              <div className="inline-flex rounded-full border border-border bg-surface-soft p-0.5">
                {(['1mo', '3mo', '6mo', '1y'] as const).map((r) => (
                  <button
                    key={r}
                    type="button"
                    onClick={() => setRange(r)}
                    className={`rounded-full px-2.5 py-1 text-xs font-medium transition ${
                      range === r ? 'bg-forest text-white' : 'text-muted hover:text-ink'
                    }`}
                  >
                    {r}
                  </button>
                ))}
              </div>
            }
            footer={
              history
                ? `Source: ${history.meta.source} · updated ${formatIstTime(history.meta.as_of)} · may be delayed`
                : undefined
            }
          >
            {history && (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={history.bars}>
                  <CartesianGrid stroke={palette.border} strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="date"
                    tick={{ fontSize: 11, fill: palette.muted }}
                    tickFormatter={(d: string) => d.slice(5)}
                  />
                  <YAxis
                    domain={['dataMin - 10', 'dataMax + 10']}
                    tick={{ fontSize: 11, fill: palette.muted }}
                    width={54}
                  />
                  <Tooltip formatter={(val: number) => [formatInr(val, 2), 'Close']} />
                  <Area
                    type="monotone"
                    dataKey="close"
                    stroke={palette.forest}
                    fill={palette.mint}
                    strokeWidth={2}
                  />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </ChartCard>
        </div>

        <div className="lg:col-span-5">
          <ChartCard
            title="Daily Volume"
            subtitle="Shares traded per session"
            loading={marketLoading}
            empty={!marketLoading && (!history || history.bars.length === 0)}
            error={marketError}
            heightClass="h-64"
          >
            {history && (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={history.bars}>
                  <CartesianGrid stroke={palette.border} strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="date"
                    tick={{ fontSize: 11, fill: palette.muted }}
                    tickFormatter={(d: string) => d.slice(5)}
                  />
                  <YAxis
                    tick={{ fontSize: 11, fill: palette.muted }}
                    tickFormatter={(v: number) => `${Math.round(v / 100000)}L`}
                    width={44}
                  />
                  <Tooltip formatter={(val: number) => [formatIndianNumber(val, 0), 'Volume']} />
                  <Bar dataKey="volume" fill={palette.accent} radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </ChartCard>
        </div>
      </div>

      {/* Statements & News */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="lg:col-span-6">
          <Card
            title={t('research.statements')}
            subtitle="Filing-derived revenue, profit, margin, and leverage figures"
            action={
              <span className="text-xs text-muted">
                Glossary: <GlossaryTerm term="EBITDA" /> · <GlossaryTerm term="P/E ratio" />
              </span>
            }
          >
            {activeReport?.statements && activeReport.statements.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[380px] text-left text-xs sm:text-sm">
                  <thead>
                    <tr className="border-b border-border text-[11px] uppercase tracking-wider text-muted">
                      <th className="py-2 pr-3 font-medium">Metric</th>
                      <th className="py-2 pr-3 font-medium">Latest</th>
                      <th className="py-2 pr-3 font-medium">Prior</th>
                      <th className="py-2 font-medium text-right">YoY</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {activeReport.statements.map((row) => (
                      <tr key={row.metric}>
                        <td className="py-2.5 pr-3 font-medium text-ink">{row.metric}</td>
                        <td className="py-2.5 pr-3 tabular-nums text-ink">{row.latest}</td>
                        <td className="py-2.5 pr-3 tabular-nums text-muted">{row.prior}</td>
                        <td className="py-2.5 text-right font-semibold tabular-nums text-positive">
                          {row.yoy_change}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState
                title="No structured statement table yet"
                description="Generate a cited report above to extract verified financial performance figures."
              />
            )}
          </Card>
        </div>

        <div className="lg:col-span-6">
          <Card title={t('research.news')} subtitle="Recent press and exchange disclosures">
            {news.length === 0 ? (
              <EmptyState
                title="No recent news found"
                description="Headlines for this symbol will appear here once retrieved."
              />
            ) : (
              <div className="divide-y divide-border">
                {news.map((item) => (
                  <article key={item.id} className="py-2.5 first:pt-0 last:pb-0">
                    <a
                      href={item.url}
                      target="_blank"
                      rel="noreferrer"
                      className="group text-xs font-medium text-ink hover:text-forest sm:text-sm"
                    >
                      <span>{tr(item.title)}</span>
                      <ExternalLink className="ml-1 inline h-3 w-3 opacity-60" aria-hidden />
                    </a>
                    <div className="mt-1 flex items-center gap-2 text-[11px] text-muted">
                      <span className="font-medium text-ink">{item.source}</span>
                      <span>· {formatIstTime(item.published_at)}</span>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>

      {/* Explainer Panel for Report */}
      {reportSummaryText && (
        <ExplainerPanel
          title="Explain Report Like I'm New"
          sourceText={reportSummaryText}
        />
      )}

      {/* Cited Research Report Sections */}
      {reportLoading ? (
        <SkeletonCard lines={6} />
      ) : reportError ? (
        <ErrorState message={reportError} onRetry={() => void loadReports()} />
      ) : !activeReport ? (
        <EmptyState
          title={`No saved research report for ${ticker}`}
          description="Click Generate Cited Report above to run the Boss Agent, Shield scanner, and deterministic Citation Verifier."
          action={
            <button
              type="button"
              onClick={handleRunResearch}
              className="rounded-full bg-forest px-4 py-2 text-xs font-semibold text-white hover:bg-forest-hover"
            >
              Generate Report
            </button>
          }
        />
      ) : (
        <div id="verified-research-report">
        <Card
          title={`${t('research.reportTitle')} · ${activeReport.company_name}`}
          subtitle={`${activeReport.verified_claims} verified of ${activeReport.total_claims} extracted claims · Unverified claims excluded from report body`}
          action={
            <div className="flex flex-wrap items-center gap-2">
              {reports.length > 1 && (
                <select
                  aria-label="Select saved report"
                  value={activeReport.id}
                  onChange={(e) => void loadReports(e.target.value)}
                  className="rounded-full border border-border bg-surface-soft px-3 py-1 text-xs text-ink"
                >
                  {reports.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.ticker} ({r.citation_score.toFixed(0)}%)
                    </option>
                  ))}
                </select>
              )}
              <Badge
                variant={activeReport.citation_score >= 80 ? 'verified' : 'unverified'}
                label={`Citation Score ${activeReport.citation_score.toFixed(1)}%`}
                size="md"
              />
              <Link
                to={`/evidence?report_id=${encodeURIComponent(activeReport.id)}`}
                className="inline-flex items-center gap-1 rounded-full border border-border bg-surface-soft px-3 py-1 text-xs font-medium text-forest hover:bg-cream"
              >
                <FileCheck2 className="h-3.5 w-3.5" aria-hidden />
                <span>Inspect Evidence</span>
              </Link>
            </div>
          }
        >
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {SECTION_LABELS.map(({ key, title }) => {
              const rawBullets = activeReport.sections[key] as ReportBullet[];
              // Strict PRD F2 rule: unverified claims excluded from report body
              const verifiedBullets = rawBullets.filter(
                (b) =>
                  b.claim_ids.length === 0 ||
                  b.claim_ids.some((cid) => !unverifiedClaimIds.has(cid))
              );

              return (
                <div key={key} className="rounded-xl border border-border bg-surface-soft p-4">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-forest">
                    {title}
                  </h3>
                  {verifiedBullets.length === 0 ? (
                    <p className="mt-2 text-xs italic text-muted">
                      Not available from verified claims.
                    </p>
                  ) : (
                    <ul className="mt-2.5 space-y-2.5 text-xs leading-relaxed text-ink sm:text-sm">
                      {verifiedBullets.map((bullet, idx) => (
                        <li key={idx}>
                          <span>{tr(bullet.text)}</span>{' '}
                          <span className="inline-flex flex-wrap gap-1 align-middle">
                            {bullet.claim_ids
                              .filter((cid) => !unverifiedClaimIds.has(cid))
                              .map((cid) => {
                                const claimIdx = activeReport.claims.findIndex((c) => c.id === cid);
                                const claim = claimIdx >= 0 ? activeReport.claims[claimIdx] : undefined;
                                return claim ? (
                                  <CitationChip
                                    key={cid}
                                    claim={claim}
                                    evidence={activeReport.evidence}
                                    label={`C${claimIdx + 1}`}
                                  />
                                ) : null;
                              })}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              );
            })}
          </div>
        </Card>
        </div>
      )}
    </div>
  );
};

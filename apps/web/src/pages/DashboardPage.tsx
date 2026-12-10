import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowUpRight,
  ExternalLink,
  RefreshCw,
  ShieldCheck,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import {
  Area,
  AreaChart,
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
  DisclaimerBanner,
  EmptyState,
  ErrorState,
  SkeletonCard,
  SkeletonTile,
  StatTile,
} from '@/components/ui';
import { api, setMockModeOverride, shouldUseMocks } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { DASHBOARD_REFRESH_MS, MARKET_HOLIDAY_NOTE } from '@/lib/constants';
import {
  formatIndianNumber,
  formatInr,
  formatIstTime,
  formatRelativeTime,
  formatSignedPct,
} from '@/lib/format';
import { getChartPalette } from '@/lib/tokens';
import {
  ActivityLogItem,
  MarketIndicesResponse,
  MarketMoversResponse,
  MarketNewsResponse,
  PortfolioResponse,
  ResearchSummaryItem,
} from '@/types/api';

interface DashboardState {
  indices: MarketIndicesResponse | null;
  movers: MarketMoversResponse | null;
  news: MarketNewsResponse | null;
  portfolio: PortfolioResponse | null;
  activity: ActivityLogItem[];
  latestReport: ResearchSummaryItem | null;
}

export const DashboardPage: React.FC = () => {
  const { user } = useAuth();
  const navigate = useNavigate();
  const palette = getChartPalette();

  const [data, setData] = useState<DashboardState>({
    indices: null,
    movers: null,
    news: null,
    portfolio: null,
    activity: [],
    latestReport: null,
  });
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedIndexIdx, setSelectedIndexIdx] = useState(0);
  const [moversTab, setMoversTab] = useState<'gainers' | 'losers'>('gainers');
  const [lastUpdatedIso, setLastUpdatedIso] = useState<string>(new Date().toISOString());

  const loadDashboard = useCallback(async (isBackground = false) => {
    if (isBackground) {
      setRefreshing(true);
    } else {
      setLoading(true);
    }
    setError(null);

    try {
      const [indices, movers, news, portfolio, activity, reports] = await Promise.all([
        api.getMarketIndices(),
        api.getMarketMovers(),
        api.getMarketNews(6),
        api.getPortfolio(),
        api.getActivity(5),
        api.listResearchReports().catch(() => []),
      ]);
      setData({
        indices,
        movers,
        news,
        portfolio,
        activity,
        latestReport: reports.length > 0 ? reports[0] : null,
      });
      setLastUpdatedIso(indices.meta.as_of || new Date().toISOString());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load dashboard data.');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboard(false);
    const interval = setInterval(() => {
      void loadDashboard(true);
    }, DASHBOARD_REFRESH_MS);
    return () => clearInterval(interval);
  }, [loadDashboard]);

  const nifty = data.indices?.indices[0];
  const sensex = data.indices?.indices[1];
  const activeIndex = data.indices?.indices[selectedIndexIdx] ?? nifty;
  const freshnessLabel = `Source: ${data.indices?.meta.source || 'yfinance'} · updated ${formatIstTime(
    lastUpdatedIso
  )} · may be delayed`;

  return (
    <div className="space-y-6">
      {/* Header + Freshness */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-accent">
            Indian Equity Research Desk
          </p>
          <h1 className="mt-1 font-display text-3xl tracking-tight text-ink sm:text-4xl">
            Welcome back, {user?.displayName || 'Aarav'}
          </h1>
          <p className="mt-1 text-xs text-muted">{freshnessLabel}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-full border border-border bg-surface px-3 py-1 text-[11px] text-muted">
            Auto-refreshes every 60s
          </span>
          <button
            type="button"
            onClick={() => void loadDashboard(true)}
            disabled={refreshing}
            className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-3.5 py-1.5 text-xs font-medium text-ink shadow-sm transition hover:bg-cream-deep disabled:opacity-60"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`}
              aria-hidden
            />
            <span>{refreshing ? 'Refreshing...' : 'Refresh'}</span>
          </button>
        </div>
      </div>

      <DisclaimerBanner compact extraNote={MARKET_HOLIDAY_NOTE} />

      {error && (
        <div className="space-y-2">
          <ErrorState message={error} onRetry={() => void loadDashboard(false)} />
          {!shouldUseMocks() && (
            <button
              type="button"
              onClick={() => {
                setMockModeOverride(true);
                window.location.reload();
              }}
              className="rounded-full border border-border bg-surface px-4 py-1.5 text-xs font-semibold text-forest hover:bg-cream-deep"
            >
              Switch back to Mocks On
            </button>
          )}
        </div>
      )}

      {/* Top Hero Stat Tiles */}
      {loading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <SkeletonTile />
          <SkeletonTile />
          <SkeletonTile />
          <SkeletonTile />
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {nifty && (
            <StatTile
              label="NIFTY 50"
              value={formatIndianNumber(nifty.value)}
              delta={`${nifty.change >= 0 ? '+' : ''}${formatIndianNumber(nifty.change)} (${formatSignedPct(
                nifty.change_pct
              )})`}
              deltaPct={nifty.change_pct}
              sparkline={nifty.series.map((p) => p.value)}
              subtitle={`1M trajectory · ${data.indices?.meta.cached ? 'Cached' : 'Live'}`}
              badge={<Badge variant={data.indices?.meta.cached ? 'cached' : 'live'} />}
              onClick={() => setSelectedIndexIdx(0)}
            />
          )}

          {sensex && (
            <StatTile
              label="SENSEX"
              value={formatIndianNumber(sensex.value)}
              delta={`${sensex.change >= 0 ? '+' : ''}${formatIndianNumber(sensex.change)} (${formatSignedPct(
                sensex.change_pct
              )})`}
              deltaPct={sensex.change_pct}
              sparkline={sensex.series.map((p) => p.value)}
              subtitle={`30-stock benchmark · ${data.indices?.meta.cached ? 'Cached' : 'Live'}`}
              badge={<Badge variant={data.indices?.meta.cached ? 'cached' : 'live'} />}
              onClick={() => setSelectedIndexIdx(1)}
            />
          )}

          {data.portfolio && (
            <StatTile
              label="Paper Portfolio"
              value={formatInr(data.portfolio.total_value)}
              delta={`${formatInr(data.portfolio.total_pnl)} (${formatSignedPct(
                data.portfolio.total_pnl_pct
              )})`}
              deltaPct={data.portfolio.total_pnl_pct}
              subtitle={`Cash ${formatInr(data.portfolio.cash)} · ${data.portfolio.holdings.length} holdings`}
              badge={<Badge variant="verified" label="Limits OK" />}
              onClick={() => navigate('/portfolio')}
            />
          )}

          <StatTile
            label="Latest Citation Score"
            value={data.latestReport ? `${data.latestReport.citation_score}%` : '—'}
            delta={
              data.latestReport
                ? `${data.latestReport.verified_claims} / ${data.latestReport.total_claims} verified`
                : 'No reports yet'
            }
            deltaPct={data.latestReport ? 1 : 0}
            subtitle={
              data.latestReport
                ? `${data.latestReport.ticker} · Shield clean`
                : 'Run AI Research Desk for live citations'
            }
            badge={
              <Badge
                variant={data.latestReport ? 'verified' : 'neutral'}
                label={data.latestReport ? 'Verified' : 'Ready'}
              />
            }
            onClick={() =>
              navigate(
                `/research?ticker=${encodeURIComponent(data.latestReport?.ticker || 'RELIANCE.NS')}`
              )
            }
          />
        </div>
      )}

      {/* Main Grid: Chart + Movers */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <ChartCard
            title={`${activeIndex?.name || 'NIFTY 50'} — 1 Month Performance`}
            subtitle="Select NIFTY 50 or SENSEX to inspect closing trend"
            loading={loading}
            empty={!loading && (!activeIndex || activeIndex.series.length === 0)}
            error={error}
            onRetry={() => void loadDashboard(false)}
            heightClass="h-72"
            action={
              <div className="inline-flex rounded-full border border-border bg-surface-soft p-0.5">
                {(data.indices?.indices ?? []).map((idxItem, idx) => (
                  <button
                    key={idxItem.symbol}
                    type="button"
                    onClick={() => setSelectedIndexIdx(idx)}
                    className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                      selectedIndexIdx === idx
                        ? 'bg-forest text-white'
                        : 'text-muted hover:text-ink'
                    }`}
                  >
                    {idxItem.name}
                  </button>
                ))}
              </div>
            }
            footer={freshnessLabel}
          >
            {activeIndex && (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart
                  data={activeIndex.series}
                  margin={{ top: 8, right: 8, left: 4, bottom: 0 }}
                >
                  <CartesianGrid stroke={palette.border} strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="date"
                    tick={{ fontSize: 11, fill: palette.muted }}
                    tickFormatter={(val: string) => val.slice(5)}
                    axisLine={false}
                    tickLine={false}
                  />
                  <YAxis
                    domain={['dataMin - 150', 'dataMax + 150']}
                    tick={{ fontSize: 11, fill: palette.muted }}
                    tickFormatter={(val: number) => formatIndianNumber(val, 0)}
                    width={62}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip
                    formatter={(val: number) => [formatIndianNumber(val), activeIndex.name]}
                    labelFormatter={(label: string) => `Date: ${label}`}
                    contentStyle={{
                      backgroundColor: palette.surface,
                      borderColor: palette.border,
                      borderRadius: '12px',
                      fontSize: '12px',
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="value"
                    stroke={palette.forest}
                    fill={palette.mint}
                    strokeWidth={2.25}
                  />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </ChartCard>
        </div>

        {/* NIFTY 50 Top Movers */}
        <div className="lg:col-span-5">
          {loading ? (
            <SkeletonCard lines={6} />
          ) : (
            <Card
              title="NIFTY 50 Movers"
              subtitle="Click any stock to open AI Research Desk"
              action={
                <div className="inline-flex rounded-full border border-border bg-surface-soft p-0.5">
                  <button
                    type="button"
                    onClick={() => setMoversTab('gainers')}
                    className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                      moversTab === 'gainers'
                        ? 'bg-pastel-mint text-pastel-mint-text'
                        : 'text-muted hover:text-ink'
                    }`}
                  >
                    Gainers
                  </button>
                  <button
                    type="button"
                    onClick={() => setMoversTab('losers')}
                    className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                      moversTab === 'losers'
                        ? 'bg-pastel-rose text-pastel-rose-text'
                        : 'text-muted hover:text-ink'
                    }`}
                  >
                    Losers
                  </button>
                </div>
              }
            >
              {(() => {
                const list =
                  moversTab === 'gainers' ? data.movers?.gainers ?? [] : data.movers?.losers ?? [];
                if (list.length === 0) {
                  return (
                    <EmptyState
                      title="No mover data"
                      description="NIFTY 50 movers are currently unavailable."
                    />
                  );
                }
                return (
                  <div className="divide-y divide-border">
                    {list.map((item) => {
                      const isUp = item.change_pct >= 0;
                      return (
                        <button
                          key={item.ticker}
                          type="button"
                          onClick={() => navigate(`/research?ticker=${encodeURIComponent(item.ticker)}`)}
                          className="flex w-full items-center justify-between gap-3 py-2.5 text-left transition hover:bg-surface-soft"
                        >
                          <div className="min-w-0">
                            <div className="flex items-center gap-2">
                              <span className="truncate text-sm font-semibold text-ink">
                                {item.name}
                              </span>
                            </div>
                            <div className="text-[11px] text-muted">
                              {item.ticker} · {item.sector}
                            </div>
                          </div>

                          <div className="shrink-0 text-right">
                            <div className="text-sm font-semibold text-ink tabular-nums">
                              {formatInr(item.price, 2)}
                            </div>
                            <div
                              className={`inline-flex items-center gap-1 text-xs font-semibold tabular-nums ${
                                isUp ? 'text-positive' : 'text-danger'
                              }`}
                            >
                              {isUp ? (
                                <TrendingUp className="h-3 w-3" aria-hidden />
                              ) : (
                                <TrendingDown className="h-3 w-3" aria-hidden />
                              )}
                              <span>{formatSignedPct(item.change_pct)}</span>
                            </div>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                );
              })()}
            </Card>
          )}
        </div>
      </div>

      {/* Bottom Grid: Market News + AI Activity Feed */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* News (>= 5 items) */}
        <div className="lg:col-span-6">
          {loading ? (
            <SkeletonCard lines={6} />
          ) : (
            <Card
              title="Recent Market News"
              subtitle="Verified headlines across Indian business press and exchanges"
              action={
                <Link
                  to="/shield"
                  className="inline-flex items-center gap-1 text-xs font-medium text-forest hover:underline"
                >
                  <ShieldCheck className="h-3.5 w-3.5" aria-hidden />
                  <span>Check a rumour</span>
                </Link>
              }
            >
              {!data.news || data.news.items.length === 0 ? (
                <EmptyState
                  title="No headlines loaded"
                  description="News headlines will refresh on the next polling cycle."
                />
              ) : (
                <div className="divide-y divide-border">
                  {data.news.items.map((news) => (
                    <article key={news.id} className="py-3 first:pt-0 last:pb-0">
                      <div className="flex items-start justify-between gap-3">
                        <a
                          href={news.url}
                          target="_blank"
                          rel="noreferrer"
                          className="group text-sm font-medium leading-snug text-ink hover:text-forest"
                        >
                          <span>{news.title}</span>
                          <ExternalLink
                            className="ml-1 inline h-3 w-3 opacity-60 group-hover:opacity-100"
                            aria-hidden
                          />
                        </a>
                      </div>
                      {news.summary && (
                        <p className="mt-1 text-xs text-muted">{news.summary}</p>
                      )}
                      <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-muted">
                        <span className="rounded-full border border-border bg-surface-soft px-2 py-0.5 font-medium text-ink">
                          {news.source}
                        </span>
                        <span>{formatIstTime(news.published_at)}</span>
                        <span>· {formatRelativeTime(news.published_at)}</span>
                        {news.ticker && (
                          <button
                            type="button"
                            onClick={() =>
                              navigate(`/research?ticker=${encodeURIComponent(news.ticker!)}`)
                            }
                            className="inline-flex items-center gap-0.5 font-semibold text-forest hover:underline"
                          >
                            <span>{news.ticker}</span>
                            <ArrowUpRight className="h-3 w-3" aria-hidden />
                          </button>
                        )}
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </Card>
          )}
        </div>

        {/* AI Activity Feed */}
        <div className="lg:col-span-6">
          {loading ? (
            <SkeletonCard lines={6} />
          ) : (
            <Card
              title="AI Activity Feed"
              subtitle="Per-request agent telemetry from ai_activity_log"
              action={
                <Link
                  to="/research"
                  className="inline-flex items-center gap-1 text-xs font-medium text-forest hover:underline"
                >
                  <span>Live SSE Stream</span>
                  <ArrowUpRight className="h-3.5 w-3.5" aria-hidden />
                </Link>
              }
            >
              {data.activity.length === 0 ? (
                <EmptyState
                  title="No AI runs yet"
                  description="Run a company report, debate, or Shock Lab simulation to see agent activity."
                />
              ) : (
                <div className="space-y-3">
                  {data.activity.map((item) => (
                    <div
                      key={item.id}
                      className="flex items-start justify-between gap-3 rounded-xl border border-border bg-surface-soft p-3"
                    >
                      <div className="flex min-w-0 items-start gap-3">
                        <AgentAvatar agent={item.agent} size="md" />
                        <div className="min-w-0">
                          <p className="text-xs font-medium leading-snug text-ink sm:text-sm">
                            {item.summary}
                          </p>
                          <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px] text-muted">
                            <span className="font-mono">{item.model}</span>
                            <span>· {item.latency_ms} ms</span>
                            {item.tokens_in + item.tokens_out > 0 && (
                              <span>· {item.tokens_in + item.tokens_out} tok</span>
                            )}
                            <span>· {formatRelativeTime(item.created_at)}</span>
                          </div>
                        </div>
                      </div>

                      <div className="flex shrink-0 flex-col items-end gap-1.5">
                        <Badge
                          variant={
                            item.status === 'flagged'
                              ? 'flagged'
                              : item.status === 'error'
                                ? 'contradicted'
                                : 'verified'
                          }
                          label={item.status === 'ok' ? 'Verified' : item.status}
                        />
                        {item.cache_hit && <Badge variant="cached" />}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          )}
        </div>
      </div>
    </div>
  );
};

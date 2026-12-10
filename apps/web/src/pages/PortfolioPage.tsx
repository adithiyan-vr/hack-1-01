import React, { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, PlusCircle, Sparkles, X } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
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
import { api } from '@/lib/api';
import { formatInr, formatIstTime, formatSignedPct } from '@/lib/format';
import { useT, useTranslatedMap } from '@/lib/i18n';
import { getChartPalette } from '@/lib/tokens';
import companiesMock from '@/mocks/companies.json';
import {
  ApiError,
  CompanySearchItem,
  PortfolioAiBuildResponse,
  PortfolioLimits,
  PortfolioResponse,
} from '@/types/api';

interface ToastMessage {
  kind: 'error' | 'success';
  title: string;
  body: string;
}

export const PortfolioPage: React.FC = () => {
  const palette = getChartPalette();
  const pieColors = [
    palette.forest,
    palette.accent,
    palette.skyText,
    palette.sandText,
    palette.lavenderText,
    palette.muted,
  ];

  const [portfolio, setPortfolio] = useState<PortfolioResponse | null>(null);
  const [limits, setLimits] = useState<PortfolioLimits | null>(null);
  const [aiProposal, setAiProposal] = useState<PortfolioAiBuildResponse | null>(null);
  const [ticker, setTicker] = useState('SUNPHARMA.NS');
  const [side, setSide] = useState<'buy' | 'sell'>('buy');
  const [quantity, setQuantity] = useState(2);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [aiLoading, setAiLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastMessage | null>(null);

  const loadPortfolio = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [pRes, lRes] = await Promise.all([api.getPortfolio(), api.getPortfolioLimits()]);
      setPortfolio(pRes);
      setLimits(lRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load paper portfolio.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPortfolio();
  }, [loadPortfolio]);

  const submitTrade = async (tradeTicker: string, tradeSide: 'buy' | 'sell', tradeQty: number) => {
    setSubmitting(true);
    try {
      const updated = await api.placeTrade({
        ticker: tradeTicker,
        side: tradeSide,
        quantity: tradeQty,
      });
      setPortfolio(updated);
      setToast({
        kind: 'success',
        title: `Paper ${tradeSide.toUpperCase()} executed`,
        body: `${tradeQty} × ${tradeTicker} settled inside portfolio limits.`,
      });
    } catch (err) {
      const isViolation = err instanceof ApiError && err.code === 'LIMIT_VIOLATION';
      const ruleTag =
        err instanceof ApiError && err.details?.rule
          ? ` (Rule: ${String(err.details.rule)})`
          : '';
      setToast({
        kind: 'error',
        title: isViolation ? `Trade Blocked — Limit Violation${ruleTag}` : 'Trade Rejected',
        body: err instanceof Error ? err.message : 'Unable to place paper trade.',
      });
    } finally {
      setSubmitting(false);
    }
  };

  const handleFormTrade = async (e: React.FormEvent) => {
    e.preventDefault();
    await submitTrade(ticker, side, quantity);
  };

  const handleAiBuild = async () => {
    setAiLoading(true);
    try {
      const proposal = await api.buildAiPortfolio();
      setAiProposal(proposal);
    } catch (err) {
      setToast({
        kind: 'error',
        title: 'AI Builder Unavailable',
        body: err instanceof Error ? err.message : 'Unable to generate allocation proposal.',
      });
    } finally {
      setAiLoading(false);
    }
  };

  const cashPct =
    portfolio && portfolio.total_value > 0
      ? Number(((portfolio.cash / portfolio.total_value) * 100).toFixed(1))
      : 0;

  const { t } = useT();
  const { tr } = useTranslatedMap([
    aiProposal?.summary,
    ...(aiProposal?.proposed_trades.map((pt) => pt.reason) ?? []),
  ]);

  return (
    <div className="space-y-6">
      {/* Limit-Violation / Trade Toast */}
      {toast && (
        <div
          role={toast.kind === 'error' ? 'alert' : 'status'}
          className={`fixed bottom-20 right-4 z-50 flex max-w-sm items-start gap-3 rounded-2xl border p-4 shadow-elevated md:bottom-6 ${
            toast.kind === 'error'
              ? 'border-pastel-rose-border bg-pastel-rose text-pastel-rose-text'
              : 'border-pastel-mint-border bg-pastel-mint text-pastel-mint-text'
          }`}
        >
          {toast.kind === 'error' ? (
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden />
          ) : (
            <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0" aria-hidden />
          )}
          <div className="min-w-0 flex-1 text-xs">
            <div className="font-semibold">{toast.title}</div>
            <p className="mt-0.5 text-ink">{toast.body}</p>
          </div>
          <button
            type="button"
            onClick={() => setToast(null)}
            aria-label="Dismiss notification"
            className="rounded p-1 hover:bg-surface/60"
          >
            <X className="h-3.5 w-3.5" aria-hidden />
          </button>
        </div>
      )}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-accent">
            {t('portfolio.eyebrow')}
          </p>
          <h1 className="mt-1 font-display text-3xl tracking-tight text-ink sm:text-4xl">
            {t('portfolio.title')}
          </h1>
          <p className="mt-1 text-xs text-muted">
            Starts with ₹1,00,000 virtual cash. Server-side limits enforce diversification and cash
            reserves.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handleAiBuild()}
          disabled={aiLoading}
          className="inline-flex items-center gap-1.5 self-start rounded-full bg-forest px-4 py-2 text-xs font-semibold text-white transition hover:bg-forest-hover disabled:opacity-60 sm:self-auto"
        >
          <Sparkles className="h-3.5 w-3.5" aria-hidden />
          <span>{aiLoading ? 'Building Proposal...' : t('portfolio.aiBuild')}</span>
        </button>
      </div>

      <DisclaimerBanner
        compact
        extraNote="Paper trades only — no real money, brokerage links, or tax impact."
      />

      {error && <ErrorState message={error} onRetry={() => void loadPortfolio()} />}

      {/* Summary Tiles */}
      {loading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <SkeletonTile />
          <SkeletonTile />
          <SkeletonTile />
          <SkeletonTile />
        </div>
      ) : (
        portfolio && (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatTile
              label="Total Portfolio Value"
              value={formatInr(portfolio.total_value)}
              delta={`${formatInr(portfolio.total_pnl)} (${formatSignedPct(
                portfolio.total_pnl_pct
              )})`}
              deltaPct={portfolio.total_pnl_pct}
              subtitle={`Initial capital: ${formatInr(portfolio.initial_capital)}`}
              badge={<Badge variant="verified" label="Paper Only" />}
            />
            <StatTile
              label="Virtual Cash"
              value={formatInr(portfolio.cash)}
              subtitle={`${cashPct}% of portfolio (min ${limits?.min_cash_pct ?? 5}%)`}
              badge={
                <Badge
                  variant={cashPct >= (limits?.min_cash_pct ?? 5) ? 'verified' : 'flagged'}
                  label={cashPct >= (limits?.min_cash_pct ?? 5) ? 'Buffer OK' : 'Low Cash'}
                />
              }
            />
            <StatTile
              label="Invested Equities"
              value={formatInr(portfolio.invested_value)}
              delta={`Day P&L: ${formatInr(portfolio.day_pnl)} (${formatSignedPct(
                portfolio.day_pnl_pct
              )})`}
              deltaPct={portfolio.day_pnl_pct}
              subtitle={`${portfolio.holdings.length} active holdings`}
            />
            <StatTile
              label="Policy Guardrails"
              value={`${limits?.max_stock_pct ?? 20}% / ${limits?.max_sector_pct ?? 35}%`}
              subtitle={`Stock / Sector caps · ${limits?.min_holdings ?? 5}–${
                limits?.max_holdings ?? 12
              } holdings`}
              badge={<Badge variant="supported" label="Enforced" />}
            />
          </div>
        )
      )}

      {/* AI Proposal Drawer */}
      {aiProposal && (
        <Card
          tone="mint"
          title="AI Portfolio Builder Proposal (Not Executed)"
          subtitle={tr(aiProposal.summary)}
          action={
            <Badge
              variant={aiProposal.within_limits ? 'verified' : 'flagged'}
              label={aiProposal.within_limits ? 'Within Limits' : 'Exceeds Limits'}
            />
          }
        >
          <div className="space-y-2.5">
            {aiProposal.proposed_trades.map((trade) => (
              <div
                key={trade.ticker}
                className="flex flex-col justify-between gap-3 rounded-xl border border-pastel-mint-border bg-surface p-3 sm:flex-row sm:items-center"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2 text-xs font-semibold text-ink sm:text-sm">
                    <span className="uppercase text-forest">{trade.side}</span>
                    <span>
                      {trade.quantity} × {trade.name} ({trade.ticker})
                    </span>
                  </div>
                  <p className="mt-0.5 text-xs text-muted">{tr(trade.reason)}</p>
                </div>
                <div className="flex shrink-0 items-center gap-3">
                  <span className="text-xs font-semibold tabular-nums text-ink">
                    Est. {formatInr(trade.estimated_value)}
                  </span>
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => void submitTrade(trade.ticker, trade.side, trade.quantity)}
                    className="inline-flex items-center gap-1 rounded-full bg-forest px-3 py-1.5 text-xs font-semibold text-white hover:bg-forest-hover disabled:opacity-60"
                  >
                    <PlusCircle className="h-3.5 w-3.5" aria-hidden />
                    <span>Execute Paper Trade</span>
                  </button>
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* Order Ticket + Allocation Charts */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <Card
            title="Place Paper Order"
            subtitle="Trades execute at live/cached market prices and validate concentration rules"
          >
            <form onSubmit={handleFormTrade} className="space-y-4">
              <div>
                <label htmlFor="trade-ticker" className="mb-1 block text-xs font-medium text-ink">
                  NIFTY 50 Stock
                </label>
                <select
                  id="trade-ticker"
                  value={ticker}
                  onChange={(e) => setTicker(e.target.value)}
                  className="w-full rounded-xl border border-border bg-surface-soft px-3 py-2 text-xs text-ink sm:text-sm"
                >
                  {(companiesMock as CompanySearchItem[]).map((c) => (
                    <option key={c.ticker} value={c.ticker}>
                      {c.name} ({c.ticker}) — {c.sector}
                    </option>
                  ))}
                </select>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-ink">Side</label>
                  <div className="grid grid-cols-2 rounded-xl border border-border bg-surface-soft p-1">
                    {(['buy', 'sell'] as const).map((s) => (
                      <button
                        key={s}
                        type="button"
                        onClick={() => setSide(s)}
                        className={`rounded-lg py-1.5 text-xs font-semibold uppercase transition ${
                          side === s ? 'bg-forest text-white' : 'text-muted hover:text-ink'
                        }`}
                      >
                        {s}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <label htmlFor="trade-qty" className="mb-1 block text-xs font-medium text-ink">
                    Quantity
                  </label>
                  <input
                    id="trade-qty"
                    type="number"
                    min={1}
                    max={500}
                    value={quantity}
                    onChange={(e) => setQuantity(Math.max(1, Number(e.target.value) || 1))}
                    className="w-full rounded-xl border border-border bg-surface-soft px-3 py-2 text-xs tabular-nums text-ink sm:text-sm"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="w-full rounded-full bg-forest px-4 py-2.5 text-xs font-semibold text-white transition hover:bg-forest-hover disabled:opacity-60 sm:text-sm"
              >
                {submitting ? 'Validating Limits...' : `Submit Paper ${side.toUpperCase()}`}
              </button>

              <p className="text-[11px] text-muted">
                Tip: Try buying an oversized position (&gt;20% of portfolio or dropping cash below 5%)
                to verify server-side limit violation blocking.
              </p>
            </form>
          </Card>
        </div>

        <div className="lg:col-span-7">
          <ChartCard
            title="Sector & Cash Allocation"
            subtitle="Target caps: <= 35% per sector, >= 5% cash buffer"
            loading={loading}
            empty={!loading && (!portfolio || portfolio.sector_allocation.length === 0)}
            error={error}
            heightClass="h-64"
            footer={
              portfolio
                ? `Source: ${portfolio.meta.source} · updated ${formatIstTime(
                    portfolio.meta.as_of
                  )}`
                : undefined
            }
          >
            {portfolio && (
              <div className="grid h-full grid-cols-1 gap-4 sm:grid-cols-2">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={portfolio.sector_allocation}
                      dataKey="weight_pct"
                      nameKey="sector"
                      innerRadius={45}
                      outerRadius={78}
                      paddingAngle={2}
                    >
                      {portfolio.sector_allocation.map((entry, idx) => (
                        <Cell key={entry.sector} fill={pieColors[idx % pieColors.length]} />
                      ))}
                    </Pie>
                    <Tooltip formatter={(v: number) => [`${v}%`, 'Weight']} />
                  </PieChart>
                </ResponsiveContainer>

                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={portfolio.sector_allocation}
                    layout="vertical"
                    margin={{ left: 12, right: 16 }}
                  >
                    <CartesianGrid stroke={palette.border} strokeDasharray="3 3" horizontal={false} />
                    <XAxis
                      type="number"
                      domain={[0, 40]}
                      tickFormatter={(v: number) => `${v}%`}
                      tick={{ fontSize: 11, fill: palette.muted }}
                    />
                    <YAxis
                      type="category"
                      dataKey="sector"
                      width={78}
                      tick={{ fontSize: 11, fill: palette.ink }}
                    />
                    <Tooltip formatter={(v: number) => [`${v}%`, 'Allocation']} />
                    <Bar dataKey="weight_pct" fill={palette.forest} radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </ChartCard>
        </div>
      </div>

      {/* Holdings Table */}
      {loading ? (
        <SkeletonCard lines={5} />
      ) : (
        portfolio && (
          <Card title="Current Paper Holdings" subtitle="Click +1 / -1 to rebalance quickly">
            {portfolio.holdings.length === 0 ? (
              <EmptyState
                title="No equity holdings yet"
                description="Use the paper order ticket or Build for Me proposal above to construct your portfolio."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[720px] text-left text-xs sm:text-sm">
                  <thead>
                    <tr className="border-b border-border text-[11px] uppercase tracking-wider text-muted">
                      <th className="py-2 pr-3 font-medium">Stock</th>
                      <th className="py-2 pr-3 font-medium">Sector</th>
                      <th className="py-2 pr-3 font-medium text-right">Qty</th>
                      <th className="py-2 pr-3 font-medium text-right">Avg Price</th>
                      <th className="py-2 pr-3 font-medium text-right">Live Price</th>
                      <th className="py-2 pr-3 font-medium text-right">Value</th>
                      <th className="py-2 pr-3 font-medium text-right">P&amp;L</th>
                      <th className="py-2 pr-3 font-medium text-right">Weight</th>
                      <th className="py-2 font-medium text-right">Quick Trade</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {portfolio.holdings.map((h) => (
                      <tr key={h.ticker}>
                        <td className="py-3 pr-3">
                          <div className="font-semibold text-ink">{h.name}</div>
                          <div className="text-[11px] text-muted">{h.ticker}</div>
                        </td>
                        <td className="py-3 pr-3 text-xs text-muted">{h.sector}</td>
                        <td className="py-3 pr-3 text-right tabular-nums text-ink">{h.quantity}</td>
                        <td className="py-3 pr-3 text-right tabular-nums text-muted">
                          {formatInr(h.avg_price, 2)}
                        </td>
                        <td className="py-3 pr-3 text-right tabular-nums text-ink">
                          {formatInr(h.current_price, 2)}
                        </td>
                        <td className="py-3 pr-3 text-right font-medium tabular-nums text-ink">
                          {formatInr(h.market_value, 0)}
                        </td>
                        <td
                          className={`py-3 pr-3 text-right font-semibold tabular-nums ${
                            h.pnl >= 0 ? 'text-positive' : 'text-danger'
                          }`}
                        >
                          {formatInr(h.pnl, 0)} ({formatSignedPct(h.pnl_pct)})
                        </td>
                        <td className="py-3 pr-3 text-right tabular-nums text-ink">
                          {h.weight_pct.toFixed(1)}%
                        </td>
                        <td className="py-3 text-right">
                          <div className="inline-flex gap-1">
                            <button
                              type="button"
                              disabled={submitting}
                              onClick={() => void submitTrade(h.ticker, 'buy', 1)}
                              className="rounded-full border border-border bg-surface-soft px-2.5 py-1 text-[11px] font-semibold text-forest hover:bg-pastel-mint"
                            >
                              +1
                            </button>
                            <button
                              type="button"
                              disabled={submitting}
                              onClick={() => void submitTrade(h.ticker, 'sell', 1)}
                              className="rounded-full border border-border bg-surface-soft px-2.5 py-1 text-[11px] font-semibold text-danger hover:bg-pastel-rose"
                            >
                              -1
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        )
      )}
    </div>
  );
};

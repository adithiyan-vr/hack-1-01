import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Sparkles } from 'lucide-react';
import {
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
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
  GlossaryTerm,
  SkeletonCard,
  SkeletonTile,
  StatTile,
} from '@/components/ui';
import { api } from '@/lib/api';
import { formatIstTime } from '@/lib/format';
import { useT, useTranslatedMap } from '@/lib/i18n';
import { getChartPalette } from '@/lib/tokens';
import { Forecast, ForecastMetricsResponse } from '@/types/api';

export const ForecastCentrePage: React.FC = () => {
  const palette = getChartPalette();

  const [forecasts, setForecasts] = useState<Forecast[]>([]);
  const [metrics, setMetrics] = useState<ForecastMetricsResponse | null>(null);
  const [kindFilter, setKindFilter] = useState<'all' | 'live' | 'backtest'>('all');
  const [tickerInput, setTickerInput] = useState('TCS.NS');
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [fcList, met] = await Promise.all([
        api.getForecasts({ kind: kindFilter === 'all' ? undefined : kindFilter }),
        api.getForecastMetrics(),
      ]);
      setForecasts(fcList);
      setMetrics(met);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load forecasts and metrics.');
    } finally {
      setLoading(false);
    }
  }, [kindFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = tickerInput.trim().toUpperCase();
    if (!cleaned) return;
    setGenerating(true);
    setError(null);
    try {
      const created = await api.generateForecast(cleaned);
      setForecasts((prev) => [created, ...prev]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to generate forecast.');
    } finally {
      setGenerating(false);
    }
  };

  const brierDelta = useMemo(() => {
    if (!metrics) return null;
    return Number((metrics.base_rate_brier - metrics.brier).toFixed(3));
  }, [metrics]);

  const reliabilityChartData = useMemo(() => {
    if (!metrics) return [];
    return metrics.reliability_bins.map((b) => ({
      ...b,
      perfect: b.predicted_mean,
    }));
  }, [metrics]);

  const { t } = useT();
  const { tr } = useTranslatedMap(forecasts.map((f) => f.adjustment_reason));

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-accent">
            {t('forecast.eyebrow')}
          </p>
          <h1 className="mt-1 font-display text-3xl tracking-tight text-ink sm:text-4xl">
            {t('forecast.title')}
          </h1>
          <p className="mt-1 text-xs text-muted">
            Model-estimated probability a stock beats NIFTY 50 over 20 trading days (quant baseline
            + bounded ±10 pp adjustment, clamped 5–95%).
          </p>
        </div>

        <AgentAvatar agent="forecast" showLabel size="md" />
      </div>

      <DisclaimerBanner
        extraNote="Forecasts represent model-estimated probabilities, not buy/sell advice. Past walk-forward calibration does not guarantee future performance."
      />

      {/* Generate Form */}
      <Card
        title="Generate Live 20-Day Forecast"
        subtitle="Combines calibrated logistic regression baseline with bounded LLM adjustment"
      >
        <form onSubmit={handleGenerate} className="flex flex-wrap items-end gap-3">
          <div className="w-full sm:w-56">
            <label htmlFor="forecast-ticker" className="mb-1 block text-xs font-medium text-ink">
              NSE Ticker
            </label>
            <input
              id="forecast-ticker"
              type="text"
              value={tickerInput}
              onChange={(e) => setTickerInput(e.target.value)}
              placeholder="e.g. TCS.NS"
              className="w-full rounded-xl border border-border bg-surface-soft px-3 py-2 text-xs text-ink sm:text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={generating}
            className="inline-flex items-center gap-1.5 rounded-full bg-forest px-4 py-2 text-xs font-semibold text-white transition hover:bg-forest-hover disabled:opacity-60"
          >
            <Sparkles className="h-3.5 w-3.5" aria-hidden />
            <span>{generating ? 'Computing...' : t('forecast.generate')}</span>
          </button>
        </form>
      </Card>

      {error && <ErrorState message={error} onRetry={() => void loadData()} />}

      {/* Validation Metrics Row */}
      {loading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <SkeletonTile />
          <SkeletonTile />
          <SkeletonTile />
          <SkeletonTile />
        </div>
      ) : (
        metrics && (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatTile
              label={t('forecast.brier')}
              value={metrics.brier.toFixed(3)}
              delta={
                brierDelta !== null
                  ? brierDelta > 0
                    ? `${brierDelta.toFixed(3)} better than baseline`
                    : `${Math.abs(brierDelta).toFixed(3)} vs baseline`
                  : undefined
              }
              deltaPct={brierDelta !== null && brierDelta > 0 ? 1 : 0}
              subtitle="Lower is better (0 = perfect)"
              badge={
                <Badge
                  variant={metrics.brier <= metrics.base_rate_brier ? 'verified' : 'unverified'}
                  label={metrics.brier < metrics.base_rate_brier ? 'Beats Baseline' : 'Parity'}
                />
              }
            />
            <StatTile
              label="Base-Rate Brier"
              value={metrics.base_rate_brier.toFixed(3)}
              subtitle="Naive historical base-rate reference"
            />
            <StatTile
              label="Validation Log Loss"
              value={metrics.log_loss.toFixed(3)}
              subtitle="Walk-forward 20-day embargo window"
            />
            <StatTile
              label="Evaluated Samples (n)"
              value={String(metrics.n)}
              subtitle="Backtest outcomes resolved"
              badge={<Badge variant="backtest" />}
            />
          </div>
        )
      )}

      {/* Reliability Diagram */}
      <ChartCard
        title="Reliability Diagram (Calibration Curve)"
        subtitle="Compares model predicted probability bins against observed outperformance frequencies"
        loading={loading}
        empty={!loading && reliabilityChartData.length === 0}
        error={error}
        heightClass="h-72"
        action={
          <span className="text-xs text-muted">
            Learn: <GlossaryTerm term="Brier score" />
          </span>
        }
        footer="Dashed line marks perfect calibration (observed frequency = predicted probability)."
      >
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart
            data={reliabilityChartData}
            margin={{ top: 10, right: 20, bottom: 10, left: 0 }}
          >
            <CartesianGrid stroke={palette.border} strokeDasharray="3 3" />
            <XAxis
              dataKey="predicted_mean"
              type="number"
              domain={[0, 1]}
              tickFormatter={(v: number) => `${Math.round(v * 100)}%`}
              tick={{ fontSize: 11, fill: palette.muted }}
              label={{ value: 'Predicted Probability', position: 'insideBottom', offset: -4, fontSize: 11 }}
            />
            <YAxis
              type="number"
              domain={[0, 1]}
              tickFormatter={(v: number) => `${Math.round(v * 100)}%`}
              tick={{ fontSize: 11, fill: palette.muted }}
              width={46}
            />
            <Tooltip
              formatter={(value: number, name: string) => [
                `${(value * 100).toFixed(1)}%`,
                name === 'observed_freq' ? 'Observed Frequency' : 'Perfect Calibration',
              ]}
            />
            <ReferenceLine y={0.5} stroke={palette.border} strokeDasharray="3 3" />
            <Line
              type="monotone"
              dataKey="perfect"
              name="Perfect Calibration"
              stroke={palette.muted}
              strokeDasharray="4 4"
              dot={false}
            />
            <Line
              type="monotone"
              dataKey="observed_freq"
              name="Observed Frequency"
              stroke={palette.forest}
              strokeWidth={2.5}
            />
            <Scatter dataKey="observed_freq" fill={palette.accent} />
          </ComposedChart>
        </ResponsiveContainer>
      </ChartCard>

      {/* Forecasts Table */}
      {loading ? (
        <SkeletonCard lines={6} />
      ) : (
        <Card
          title="Forecast Ledger"
          subtitle="Every record is labelled Live or Backtest with baseline + bounded LLM adjustment"
          action={
            <div className="inline-flex rounded-full border border-border bg-surface-soft p-0.5">
              {(['all', 'live', 'backtest'] as const).map((k) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setKindFilter(k)}
                  className={`rounded-full px-3 py-1 text-xs font-medium capitalize transition ${
                    kindFilter === k ? 'bg-forest text-white' : 'text-muted hover:text-ink'
                  }`}
                >
                  {k}
                </button>
              ))}
            </div>
          }
        >
          {forecasts.length === 0 ? (
            <EmptyState
              title="No forecasts match filter"
              description="Generate a live forecast above or switch between Live and Backtest views."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[740px] text-left text-xs sm:text-sm">
                <thead>
                  <tr className="border-b border-border text-[11px] uppercase tracking-wider text-muted">
                    <th className="py-2 pr-3 font-medium">Ticker</th>
                    <th className="py-2 pr-3 font-medium">Kind</th>
                    <th className="py-2 pr-3 font-medium">Model Probability</th>
                    <th className="py-2 pr-3 font-medium">Quant + Adjustment</th>
                    <th className="py-2 pr-3 font-medium">Confidence</th>
                    <th className="py-2 pr-3 font-medium">Horizon</th>
                    <th className="py-2 pr-3 font-medium">Status / Outcome</th>
                    <th className="py-2 font-medium">Resolves</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {forecasts.map((fc) => (
                    <tr key={fc.id} className="align-top">
                      <td className="py-3 pr-3 font-semibold text-ink">{fc.ticker}</td>
                      <td className="py-3 pr-3">
                        <Badge variant={fc.kind === 'live' ? 'live' : 'backtest'} />
                      </td>
                      <td className="py-3 pr-3 font-serif text-lg font-medium tabular-nums text-forest">
                        {Math.round(fc.probability * 100)}%
                      </td>
                      <td className="max-w-xs py-3 pr-3 text-xs text-muted">
                        <div className="font-medium text-ink tabular-nums">
                          Base {Math.round(fc.baseline_probability * 100)}% (
                          {fc.llm_adjustment_pp >= 0 ? '+' : ''}
                          {fc.llm_adjustment_pp} pp)
                        </div>
                        <p className="mt-0.5 text-[11px]">{tr(fc.adjustment_reason)}</p>
                      </td>
                      <td className="py-3 pr-3 capitalize text-ink">{fc.confidence}</td>
                      <td className="py-3 pr-3 tabular-nums text-muted">
                        {fc.horizon_days} trading days
                      </td>
                      <td className="py-3 pr-3">
                        {fc.status === 'resolved' ? (
                          <Badge
                            variant={fc.actual_outperformed ? 'verified' : 'flagged'}
                            label={
                              fc.actual_outperformed ? 'Beat NIFTY 50' : 'Did not beat NIFTY 50'
                            }
                          />
                        ) : (
                          <Badge variant="neutral" label="Awaiting outcome" />
                        )}
                      </td>
                      <td className="py-3 text-xs text-muted">{fc.resolves_at.slice(0, 10)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="mt-3 text-[11px] text-muted">
            Updated {formatIstTime()} · Forecasts show model-estimated probabilities only.
          </p>
        </Card>
      )}
    </div>
  );
};

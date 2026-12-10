import React, { useCallback, useEffect, useState } from 'react';
import { Activity, Play, TrendingDown } from 'lucide-react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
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
  ExplainerPanel,
  GlossaryTerm,
  SkeletonCard,
  SkeletonTile,
  StatTile,
} from '@/components/ui';
import { api } from '@/lib/api';
import { formatInr, formatSignedPct } from '@/lib/format';
import { useT, useTranslatedMap } from '@/lib/i18n';
import { getChartPalette } from '@/lib/tokens';
import { RiskReplayResponse, RiskStressResponse, RiskSummaryResponse } from '@/types/api';

const STRESS_PRESETS: Array<{
  label: string;
  scenario: { type: 'market_fall' | 'sector' | 'rate_hike'; params: Record<string, unknown> };
}> = [
  { label: 'NIFTY -10% Fall', scenario: { type: 'market_fall', params: { drop_pct: 10 } } },
  { label: 'NIFTY -20% Crash', scenario: { type: 'market_fall', params: { drop_pct: 20 } } },
  { label: 'RBI Rate Hike +25 bps', scenario: { type: 'rate_hike', params: { bps: 25 } } },
  { label: 'IT Sector -12%', scenario: { type: 'sector', params: { sector: 'IT', drop_pct: 12 } } },
];

export const RiskCentrePage: React.FC = () => {
  const palette = getChartPalette();

  const [summary, setSummary] = useState<RiskSummaryResponse | null>(null);
  const [replay, setReplay] = useState<RiskReplayResponse | null>(null);
  const [stressResult, setStressResult] = useState<RiskStressResponse | null>(null);
  const [nlInput, setNlInput] = useState('What happens if NIFTY falls 15%?');
  const [loading, setLoading] = useState(true);
  const [stressLoading, setStressLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stressError, setStressError] = useState<string | null>(null);

  const loadRiskData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [sumRes, repRes] = await Promise.all([
        api.getRiskSummary(),
        api.getRiskReplay('covid_2020'),
      ]);
      setSummary(sumRes);
      setReplay(repRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load risk analytics.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadRiskData();
  }, [loadRiskData]);

  const handleRunNlStress = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!nlInput.trim()) return;
    setStressLoading(true);
    setStressError(null);
    try {
      const res = await api.runStressTest({ scenario_text: nlInput.trim() });
      setStressResult(res);
    } catch (err) {
      setStressError(err instanceof Error ? err.message : 'Unable to run stress scenario.');
    } finally {
      setStressLoading(false);
    }
  };

  const handleRunPreset = async (
    scenario: { type: 'market_fall' | 'sector' | 'rate_hike'; params: Record<string, unknown> }
  ) => {
    setStressLoading(true);
    setStressError(null);
    try {
      const res = await api.runStressTest({ scenario });
      setStressResult(res);
    } catch (err) {
      setStressError(err instanceof Error ? err.message : 'Unable to run stress preset.');
    } finally {
      setStressLoading(false);
    }
  };

  const { t } = useT();
  const { tr } = useTranslatedMap([
    replay?.summary,
    ...(summary?.assumptions ?? []),
    ...(stressResult?.assumptions ?? []),
  ]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-accent">
            {t('risk.eyebrow')}
          </p>
          <h1 className="mt-1 font-display text-3xl tracking-tight text-ink sm:text-4xl">
            {t('risk.title')}
          </h1>
          <p className="mt-1 text-xs text-muted">
            All drawdown, volatility, beta, and stress calculations run deterministically in code;
            LLM only translates scenarios and explains numbers.
          </p>
        </div>

        <AgentAvatar agent="risk" showLabel size="md" />
      </div>

      <DisclaimerBanner compact />

      {error && <ErrorState message={error} onRetry={() => void loadRiskData()} />}

      {/* Risk Metric Tiles */}
      {loading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <SkeletonTile />
          <SkeletonTile />
          <SkeletonTile />
          <SkeletonTile />
          <SkeletonTile />
        </div>
      ) : (
        summary && (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <StatTile
              label={t('risk.maxDrawdown')}
              value={`${summary.max_drawdown_pct.toFixed(1)}%`}
              subtitle="Peak-to-trough 1Y window"
              deltaPct={summary.max_drawdown_pct}
              delta="Trailing 1Y"
            />
            <StatTile
              label={t('risk.annVol')}
              value={`${summary.annualized_vol_pct.toFixed(1)}%`}
              subtitle="Daily std × √252"
            />
            <StatTile
              label={t('risk.beta')}
              value={summary.beta_vs_nifty.toFixed(2)}
              subtitle="Relative sensitivity vs ^NSEI"
            />
            <StatTile
              label={t('risk.hhi')}
              value={summary.hhi_concentration.toFixed(3)}
              subtitle="Sum of squared weights"
            />
            <StatTile
              label={t('risk.divScore')}
              value={`${summary.diversification_score}/100`}
              badge={
                <Badge
                  variant={summary.diversification_score >= 70 ? 'verified' : 'unverified'}
                  label={summary.diversification_score >= 70 ? 'Balanced' : 'Concentrated'}
                />
              }
              subtitle="Higher = less single-name risk"
            />
          </div>
        )
      )}

      {/* Glossary Quick Row */}
      <div className="flex flex-wrap items-center gap-4 text-xs text-muted">
        <span>Key terms:</span>
        <GlossaryTerm term="Drawdown" />
        <GlossaryTerm term="Beta" />
        <GlossaryTerm term="HHI" />
      </div>

      {/* Stress Test Input & Presets */}
      <Card
        title="Stress Test & Natural-Language Scenario Runner"
        subtitle="Describe a shock in plain words or run a preset — deterministic math computes the impact"
      >
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2">
            {STRESS_PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                disabled={stressLoading}
                onClick={() => void handleRunPreset(p.scenario)}
                className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-soft px-3.5 py-1.5 text-xs font-medium text-ink transition hover:bg-cream-deep disabled:opacity-60"
              >
                <TrendingDown className="h-3.5 w-3.5 text-danger" aria-hidden />
                <span>{p.label}</span>
              </button>
            ))}
          </div>

          <form onSubmit={handleRunNlStress} className="flex flex-col gap-3 sm:flex-row">
            <input
              type="text"
              value={nlInput}
              onChange={(e) => setNlInput(e.target.value)}
              placeholder='e.g. "What happens if RBI hikes rates by 50 bps?"'
              aria-label="Natural language stress test input"
              className="flex-1 rounded-xl border border-border bg-surface-soft px-3.5 py-2 text-xs text-ink placeholder:text-muted focus:border-forest focus:outline-none sm:text-sm"
            />
            <button
              type="submit"
              disabled={stressLoading}
              className="inline-flex items-center justify-center gap-1.5 rounded-full bg-forest px-5 py-2 text-xs font-semibold text-white transition hover:bg-forest-hover disabled:opacity-60"
            >
              <Play className="h-3.5 w-3.5" aria-hidden />
              <span>{stressLoading ? 'Simulating...' : t('risk.runStress')}</span>
            </button>
          </form>
        </div>
      </Card>

      {stressError && <ErrorState message={stressError} />}

      {/* Stress Output */}
      {stressResult && (
        <div className="space-y-4">
          <Card
            tone="sand"
            title={`Stress Result: ${stressResult.scenario_label}`}
            subtitle="Deterministic beta / sector sensitivity output (illustrative assumption)"
            action={
              <Badge
                variant={stressResult.portfolio_impact_pct >= -10 ? 'unverified' : 'flagged'}
                label={`${formatSignedPct(stressResult.portfolio_impact_pct)} (${formatInr(
                  stressResult.portfolio_impact_inr
                )})`}
                size="md"
              />
            }
          >
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <div className="rounded-xl border border-border bg-surface p-3">
                <div className="text-[11px] uppercase text-muted">Projected Value</div>
                <div className="mt-1 font-serif text-xl text-ink tabular-nums">
                  {formatInr(stressResult.projected_value_inr)}
                </div>
              </div>
              <div className="rounded-xl border border-border bg-surface p-3">
                <div className="text-[11px] uppercase text-muted">Estimated Impact</div>
                <div className="mt-1 font-serif text-xl text-danger tabular-nums">
                  {formatInr(stressResult.portfolio_impact_inr)} (
                  {formatSignedPct(stressResult.portfolio_impact_pct)})
                </div>
              </div>
              <div className="rounded-xl border border-border bg-surface p-3">
                <div className="text-[11px] uppercase text-muted">Scenario Type</div>
                <div className="mt-1 text-sm font-semibold uppercase text-forest">
                  {stressResult.scenario_type.replace('_', ' ')}
                </div>
              </div>
            </div>

            <div className="mt-4 overflow-x-auto rounded-xl border border-border bg-surface p-3">
              <table className="w-full min-w-[420px] text-left text-xs">
                <thead>
                  <tr className="border-b border-border text-[11px] uppercase text-muted">
                    <th className="py-1.5 pr-3">Holding</th>
                    <th className="py-1.5 pr-3">Sector</th>
                    <th className="py-1.5 pr-3 text-right">Shock %</th>
                    <th className="py-1.5 text-right">Impact (₹)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {stressResult.holdings_impact.map((row) => (
                    <tr key={row.ticker}>
                      <td className="py-2 pr-3 font-semibold text-ink">{row.ticker}</td>
                      <td className="py-2 pr-3 text-muted">{row.sector}</td>
                      <td className="py-2 pr-3 text-right tabular-nums text-danger">
                        {formatSignedPct(row.estimated_change_pct)}
                      </td>
                      <td className="py-2 text-right font-medium tabular-nums text-danger">
                        {formatInr(row.estimated_pnl)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="mt-3 text-xs text-muted">
              <strong className="text-ink">Assumptions: </strong>
              {stressResult.assumptions.join(' · ')}
            </div>
          </Card>

          <ExplainerPanel
            title="Explain Stress Impact"
            sourceText={stressResult.explanation}
          />
        </div>
      )}

      {/* Correlations + Feb-Mar 2020 Replay */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <ChartCard
            title={replay?.title || t('risk.replayTitle')}
            subtitle={replay ? `${replay.period} · Indexed to 100` : undefined}
            loading={loading}
            empty={!loading && (!replay || replay.series.length === 0)}
            error={error}
            heightClass="h-72"
            action={
              replay && (
                <Badge
                  variant="neutral"
                  label={`Portfolio ${replay.portfolio_drawdown_pct}% vs NIFTY ${replay.nifty_drawdown_pct}%`}
                />
              )
            }
            footer={replay?.summary ? tr(replay.summary) : undefined}
          >
            {replay && (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={replay.series}>
                  <CartesianGrid stroke={palette.border} strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="date"
                    tick={{ fontSize: 11, fill: palette.muted }}
                    tickFormatter={(d: string) => d.slice(5)}
                  />
                  <YAxis
                    domain={[60, 105]}
                    tick={{ fontSize: 11, fill: palette.muted }}
                    width={42}
                  />
                  <Tooltip />
                  <Legend />
                  <Line
                    type="monotone"
                    dataKey="portfolio_indexed"
                    name="Portfolio (Indexed)"
                    stroke={palette.forest}
                    strokeWidth={2.5}
                  />
                  <Line
                    type="monotone"
                    dataKey="nifty_indexed"
                    name="NIFTY 50 (Indexed)"
                    stroke={palette.danger}
                    strokeDasharray="4 4"
                    strokeWidth={2}
                  />
                </LineChart>
              </ResponsiveContainer>
            )}
          </ChartCard>
        </div>

        <div className="lg:col-span-5">
          {loading ? (
            <SkeletonCard lines={5} />
          ) : (
            <Card
              title="Concentration & Pairwise Correlations"
              subtitle="Highlights overlapping holdings that tend to move together"
              action={<Activity className="h-4 w-4 text-muted" aria-hidden />}
            >
              {!summary ? (
                <EmptyState
                  title="No risk breakdown available"
                  description="Add paper holdings to inspect sector concentration and correlation pairs."
                />
              ) : (
                <div className="space-y-4">
                  <div>
                    <h4 className="text-xs font-semibold uppercase tracking-wider text-muted">
                      Top Pairwise Correlations (1Y)
                    </h4>
                    <div className="mt-2 space-y-2">
                      {(summary.top_correlations ?? []).map((c) => (
                        <div
                          key={c.pair}
                          className="flex items-center justify-between rounded-xl border border-border bg-surface-soft px-3 py-2 text-xs"
                        >
                          <span className="font-medium text-ink">{c.pair}</span>
                          <Badge
                            variant={c.correlation >= 0.7 ? 'unverified' : 'verified'}
                            label={`r = ${c.correlation.toFixed(2)}`}
                          />
                        </div>
                      ))}
                    </div>
                  </div>

                  <div>
                    <h4 className="text-xs font-semibold uppercase tracking-wider text-muted">
                      Methodology Assumptions
                    </h4>
                    <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-muted">
                      {summary.assumptions.map((a, idx) => (
                        <li key={idx}>{tr(a)}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}
            </Card>
          )}
        </div>
      </div>
    </div>
  );
};

import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, Play, Search, Square, Sparkles } from 'lucide-react';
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
  CitationChip,
  DisclaimerBanner,
  EmptyState,
  ErrorState,
  Skeleton,
  SkeletonCard,
  SkeletonTile,
  StatTile,
} from '@/components/ui';
import { useSseStream } from '@/hooks/useSseStream';
import { MockStreamKind } from '@/lib/sse';
import { getChartPalette } from '@/lib/tokens';
import indicesMock from '@/mocks/indices.json';
import reportMock from '@/mocks/researchReport.json';
import { AgentRole, Claim, Evidence } from '@/types/api';

const ALL_AGENTS: AgentRole[] = [
  'boss',
  'research',
  'market',
  'sentiment',
  'shield',
  'bull',
  'bear',
  'neutral',
  'judge',
  'forecast',
  'risk',
  'explainer',
];

export const ComponentsDemoPage: React.FC = () => {
  const palette = getChartPalette();
  const [chartState, setChartState] = useState<'loaded' | 'loading' | 'empty' | 'error'>('loaded');
  const [streamKind, setStreamKind] = useState<MockStreamKind>('research');
  const { status, events, error: streamError, lastPingAt, isStreaming, start, stop, reset } =
    useSseStream();

  const nifty = indicesMock.indices[0];
  const sampleClaims = reportMock.claims as Claim[];
  const sampleEvidence = reportMock.evidence as Evidence[];

  const handleStartReplay = (kind: MockStreamKind) => {
    setStreamKind(kind);
    start({
      path:
        kind === 'research'
          ? '/research/RELIANCE.NS'
          : kind === 'debate'
            ? '/debates/deb-hdfc-001/stream'
            : '/shock',
      method: kind === 'debate' ? 'GET' : 'POST',
      mockKind: kind,
    });
  };

  return (
    <div className="min-h-screen bg-cream px-4 py-8 sm:px-6 lg:px-8">
      <div className="mx-auto max-w-6xl space-y-8">
        <header className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-5">
          <div>
            <Link
              to="/"
              className="inline-flex items-center gap-1.5 text-xs font-medium text-forest hover:underline"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden />
              <span>Back to Dashboard</span>
            </Link>
            <h1 className="mt-2 font-display text-3xl tracking-tight text-ink sm:text-4xl">
              Component Library & SSE Demo
            </h1>
            <p className="mt-1 text-sm text-muted">
              Storybook-less showcase for M1-02 UI primitives, H0-6 design tokens, and M1-06 SSE
              mock stream replay.
            </p>
          </div>
          <Badge variant="verified" label="H0-6 Tokens · Zero Hard-coded Hex" size="md" />
        </header>

        {/* 1. DisclaimerBanner */}
        <section className="space-y-3">
          <h2 className="font-serif text-xl font-medium text-ink">1. DisclaimerBanner</h2>
          <DisclaimerBanner extraNote="Forecasts reflect model-estimated probabilities over 20 trading days." />
        </section>

        {/* 2. StatTile */}
        <section className="space-y-3">
          <h2 className="font-serif text-xl font-medium text-ink">2. StatTile (with Sparklines)</h2>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <StatTile
              label="NIFTY 50"
              value="24,812.45"
              delta="+0.75%"
              deltaPct={0.75}
              sparkline={nifty.series.map((s) => s.value)}
              subtitle="Source: yfinance · updated 15:30 IST"
              badge={<Badge variant="live" />}
            />
            <StatTile
              label="ONGC.NS (Mover)"
              value="₹258.40"
              delta="-2.14%"
              deltaPct={-2.14}
              sparkline={[272, 270, 268, 265, 261, 258.4]}
              subtitle="Sector: Energy"
              badge={<Badge variant="cached" />}
            />
            <StatTile
              label="Paper Portfolio"
              value="₹1,04,320"
              delta="+4.32%"
              deltaPct={4.32}
              subtitle="Cash ₹14,820 · 5 holdings"
              badge={<Badge variant="verified" label="Limits OK" />}
            />
          </div>
        </section>

        {/* 3. Badges */}
        <section className="space-y-3">
          <h2 className="font-serif text-xl font-medium text-ink">
            3. Badge (Colour Always Paired With Icon)
          </h2>
          <Card>
            <div className="flex flex-wrap gap-2.5">
              <Badge variant="verified" />
              <Badge variant="unverified" />
              <Badge variant="flagged" />
              <Badge variant="supported" />
              <Badge variant="contradicted" />
              <Badge variant="neutral" label="AI Inference" />
              <Badge variant="live" />
              <Badge variant="backtest" />
              <Badge variant="cached" />
            </div>
          </Card>
        </section>

        {/* 4. AgentAvatar */}
        <section className="space-y-3">
          <h2 className="font-serif text-xl font-medium text-ink">4. AgentAvatar</h2>
          <Card>
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
              {ALL_AGENTS.map((role, idx) => (
                <div
                  key={role}
                  className="flex items-center justify-between rounded-xl border border-border bg-surface-soft px-3 py-2"
                >
                  <AgentAvatar agent={role} showLabel active={idx === 0 || idx === 4} />
                </div>
              ))}
            </div>
          </Card>
        </section>

        {/* 5. CitationChip */}
        <section className="space-y-3">
          <h2 className="font-serif text-xl font-medium text-ink">
            5. CitationChip (Click Chips to Inspect Evidence Passage)
          </h2>
          <Card
            title="Verified Report Excerpt"
            subtitle="Verified claims render mint checkmarks; unverified claims stay flagged/excluded from report body."
          >
            <div className="space-y-3 text-sm leading-relaxed text-ink">
              <p>
                Consolidated revenue grew 7.2% YoY in the latest quarterly filing{' '}
                <CitationChip claim={sampleClaims[1]} evidence={sampleEvidence} label="C2" /> while
                net debt-to-EBITDA held at 0.82x{' '}
                <CitationChip claim={sampleClaims[2]} evidence={sampleEvidence} label="C3" />.
              </p>
              <p className="text-muted">
                Unverified inference preview (shown only in Evidence Explorer):{' '}
                <CitationChip claim={sampleClaims[5]} evidence={sampleEvidence} label="C6" />
              </p>
            </div>
          </Card>
        </section>

        {/* 6. Card tones */}
        <section className="space-y-3">
          <h2 className="font-serif text-xl font-medium text-ink">6. Card Variants</h2>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <Card tone="default" title="Default Card" subtitle="Warm elevated surface">
              <p className="text-xs text-muted">Used for primary metrics and news blocks.</p>
            </Card>
            <Card tone="mint" title="Mint Tone" subtitle="Verified / constructive insight">
              <p className="text-xs text-pastel-mint-text">
                Highlights corroborated findings or passing policy checks.
              </p>
            </Card>
            <Card tone="sand" title="Sand Tone" subtitle="Caution / educational callout">
              <p className="text-xs text-pastel-sand-text">
                Surfaces unverified statements or model assumptions.
              </p>
            </Card>
          </div>
        </section>

        {/* 7. ChartCard + Skeleton + EmptyState + ErrorState */}
        <section className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="font-serif text-xl font-medium text-ink">
              7. ChartCard, Skeleton, EmptyState & ErrorState
            </h2>
            <div className="flex flex-wrap gap-1.5">
              {(['loaded', 'loading', 'empty', 'error'] as const).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => setChartState(mode)}
                  className={`rounded-full border px-3 py-1 text-xs font-medium capitalize transition ${
                    chartState === mode
                      ? 'border-forest bg-forest text-white'
                      : 'border-border bg-surface text-ink hover:bg-cream-deep'
                  }`}
                >
                  {mode}
                </button>
              ))}
            </div>
          </div>

          <ChartCard
            title="NIFTY 50 — 1 Month Trajectory"
            subtitle="Interactive toggle demonstrates loading, empty, and error states"
            loading={chartState === 'loading'}
            empty={chartState === 'empty'}
            error={
              chartState === 'error'
                ? 'Upstream yfinance adapter timed out while fetching series.'
                : null
            }
            onRetry={() => setChartState('loaded')}
            footer="Source: yfinance · updated 15:30 IST · may be delayed"
          >
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={nifty.series}>
                <CartesianGrid stroke={palette.border} strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="date"
                  tick={{ fontSize: 11, fill: palette.muted }}
                  tickFormatter={(d: string) => d.slice(5)}
                />
                <YAxis
                  domain={['dataMin - 100', 'dataMax + 100']}
                  tick={{ fontSize: 11, fill: palette.muted }}
                  width={56}
                />
                <Tooltip />
                <Area
                  type="monotone"
                  dataKey="value"
                  stroke={palette.forest}
                  fill={palette.mint}
                  strokeWidth={2}
                />
              </AreaChart>
            </ResponsiveContainer>
          </ChartCard>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <SkeletonTile />
            <SkeletonCard lines={3} />
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <EmptyState
              icon={<Search className="h-5 w-5" aria-hidden />}
              title="No matching claims"
              description="Try clearing the status filter or running research on a NIFTY 50 ticker."
            />
            <ErrorState
              message="Trade violates max single-stock concentration limit (20%)."
              requestId="req-demo-409"
              onRetry={() => setChartState('loaded')}
            />
          </div>
        </section>

        {/* 8. Skeleton primitive */}
        <section className="space-y-3">
          <h2 className="font-serif text-xl font-medium text-ink">8. Skeleton Primitives</h2>
          <Card>
            <div className="space-y-2.5">
              <Skeleton className="h-4 w-1/3" />
              <Skeleton className="h-4 w-2/3" />
              <Skeleton className="h-4 w-1/2" />
            </div>
          </Card>
        </section>

        {/* 9. M1-06 SSE Mock Stream Replay */}
        <section className="space-y-3">
          <h2 className="font-serif text-xl font-medium text-ink">
            9. SSE Fetch-Reader Hook Demo (M1-06 Mock Stream Replay)
          </h2>
          <Card
            title="Typed SSE Stream Replay"
            subtitle="Replays research, debate, or shock byte streams through fetch/ReadableStream parser."
            action={
              <div className="flex flex-wrap items-center gap-2">
                <Badge
                  variant={
                    status === 'completed'
                      ? 'verified'
                      : status === 'error'
                        ? 'flagged'
                        : isStreaming
                          ? 'live'
                          : 'neutral'
                  }
                  label={`Status: ${status}`}
                />
                {isStreaming && (
                  <button
                    type="button"
                    onClick={stop}
                    className="inline-flex items-center gap-1 rounded-full border border-pastel-rose-border bg-pastel-rose px-3 py-1 text-xs font-medium text-pastel-rose-text"
                  >
                    <Square className="h-3 w-3" aria-hidden />
                    <span>Stop</span>
                  </button>
                )}
              </div>
            }
          >
            <div className="flex flex-wrap gap-2">
              {(['research', 'debate', 'shock'] as const).map((kind) => (
                <button
                  key={kind}
                  type="button"
                  onClick={() => handleStartReplay(kind)}
                  className={`inline-flex items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-xs font-semibold capitalize transition ${
                    streamKind === kind && isStreaming
                      ? 'border-forest bg-forest text-white'
                      : 'border-border bg-surface-soft text-ink hover:bg-cream-deep'
                  }`}
                >
                  <Play className="h-3 w-3" aria-hidden />
                  <span>Replay {kind} stream</span>
                </button>
              ))}
              <button
                type="button"
                onClick={reset}
                className="rounded-full border border-border px-3 py-1.5 text-xs text-muted hover:text-ink"
              >
                Clear
              </button>
            </div>

            {streamError && (
              <div className="mt-4">
                <ErrorState message={streamError} />
              </div>
            )}

            <div className="mt-4 max-h-72 space-y-2 overflow-y-auto rounded-xl border border-border bg-surface-soft p-3">
              {events.length === 0 ? (
                <div className="flex items-center gap-2 py-6 text-xs text-muted">
                  <Sparkles className="h-4 w-4 text-forest" aria-hidden />
                  <span>Choose a stream above to watch typed SSE frames arrive in real time.</span>
                </div>
              ) : (
                events.map((evt, idx) => (
                  <div
                    key={`${evt.id ?? idx}-${evt.event}`}
                    className="rounded-lg border border-border bg-surface p-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-forest">
                        event: {evt.event}
                      </span>
                      {evt.id && <span className="font-mono text-[11px] text-muted">{evt.id}</span>}
                    </div>
                    <pre className="mt-1 overflow-x-auto font-mono text-[11px] text-ink">
                      {JSON.stringify(evt.data, null, 2)}
                    </pre>
                  </div>
                ))
              )}
            </div>

            {lastPingAt && (
              <p className="mt-2 text-[11px] text-muted">
                Last heartbeat ping received: {lastPingAt}
              </p>
            )}
          </Card>
        </section>
      </div>
    </div>
  );
};

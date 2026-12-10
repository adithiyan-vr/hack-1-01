import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { CheckCircle2, ExternalLink, Globe, History, Play, Scale, Square } from 'lucide-react';
import {
  AgentAvatar,
  Badge,
  Card,
  CitationChip,
  DisclaimerBanner,
  EmptyState,
  ErrorState,
  ExplainerPanel,
  SkeletonCard,
} from '@/components/ui';
import { useSseStream } from '@/hooks/useSseStream';
import { api } from '@/lib/api';
import { formatIstTime } from '@/lib/format';
import { useT, useTranslatedMap } from '@/lib/i18n';
import {
  Claim,
  DebateMessage,
  DebateMode,
  DebateRecord,
  DebateVerdict,
  Evidence,
} from '@/types/api';

function cleanDebateText(text: string): string {
  return text
    .replace(/\s*\[(?:[0-9a-f]{6,36}|ev|prior|web|shield)\]/gi, '')
    .replace(/\s{2,}/g, ' ')
    .trim();
}

export const DebateRoomPage: React.FC = () => {
  const [ticker, setTicker] = useState('HDFCBANK.NS');
  const [mode, setMode] = useState<DebateMode>('thesis');
  const [claimText, setClaimText] = useState(
    'Company X promoters arrested for Rs 5,000 cr fraud'
  );
  const [history, setHistory] = useState<DebateRecord[]>([]);
  const [selectedDebate, setSelectedDebate] = useState<DebateRecord | null>(null);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const hasAutoSelectedRef = useRef(false);

  const {
    status: sseStatus,
    events,
    error: sseError,
    isStreaming,
    start,
    stop,
    reset,
  } = useSseStream({
    onEvent: (evt) => {
      if (evt.event === 'error') {
        const d = (evt.data || {}) as { message?: string };
        setError(d.message || 'Debate execution failed.');
      }
    },
  });

  const loadHistory = useCallback(async () => {
    setLoadingHistory(true);
    setError(null);
    try {
      const list = await api.listDebates();
      setHistory(list);
      if (!hasAutoSelectedRef.current && list.length > 0) {
        hasAutoSelectedRef.current = true;
        setSelectedDebate(list[0]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load debate history.');
    } finally {
      setLoadingHistory(false);
    }
  }, []);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  useEffect(() => {
    if (sseStatus === 'completed') {
      void loadHistory();
    }
  }, [sseStatus, loadHistory]);

  const handleStartDebate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const { debate_id } = await api.createDebate({
        ticker: ticker.trim().toUpperCase(),
        mode,
        claim_text: mode === 'claim_check' ? claimText.trim() : undefined,
      });
      setSelectedDebate(null);
      start({
        path: `/debates/${encodeURIComponent(debate_id)}/stream`,
        method: 'GET',
        mockKind: 'debate',
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start debate.');
    }
  };

  const handleOpenHistoryItem = async (id: string) => {
    reset();
    setError(null);
    try {
      const full = await api.getDebate(id);
      setSelectedDebate(full);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load saved debate.');
    }
  };

  const streamedMessages = useMemo<DebateMessage[]>(() => {
    return events
      .filter((e) => e.event === 'message')
      .map((e, idx) => {
        const d = e.data as {
          agent: 'bull' | 'bear' | 'neutral';
          round: number;
          text: string;
          claims: Claim[];
          verified_ratio: number;
        };
        return {
          id: `stream-msg-${idx}`,
          agent: d.agent,
          round: d.round,
          text: d.text,
          claims: d.claims ?? [],
          verified_ratio: d.verified_ratio ?? 1,
          flagged: (d.verified_ratio ?? 1) < 1,
          created_at: new Date().toISOString(),
        };
      });
  }, [events]);

  const streamedVerdict = useMemo<DebateVerdict | null>(() => {
    const verdictEvent = events.find((e) => e.event === 'verdict');
    return verdictEvent ? (verdictEvent.data as DebateVerdict) : null;
  }, [events]);

  const streamedDoneMeta = useMemo<{
    evidence: Evidence[];
    platforms_checked: string[];
  }>(() => {
    const doneEvt = events.find((e) => e.event === 'done');
    if (!doneEvt || typeof doneEvt.data !== 'object' || !doneEvt.data) {
      return { evidence: [], platforms_checked: [] };
    }
    const d = doneEvt.data as { evidence?: Evidence[]; platforms_checked?: string[] };
    return {
      evidence: Array.isArray(d.evidence) ? d.evidence : [],
      platforms_checked: Array.isArray(d.platforms_checked) ? d.platforms_checked : [],
    };
  }, [events]);

  const activeMessages =
    events.length > 0 ? streamedMessages : selectedDebate?.messages ?? [];
  const activeVerdict =
    events.length > 0 ? streamedVerdict : selectedDebate?.verdict ?? null;
  const activeEvidence =
    events.length > 0 ? streamedDoneMeta.evidence : selectedDebate?.evidence ?? [];
  const activePlatforms =
    events.length > 0 ? streamedDoneMeta.platforms_checked : selectedDebate?.platforms_checked ?? [];

  const claimById = useMemo(() => {
    const map = new Map<string, Claim>();
    for (const m of activeMessages) {
      for (const c of m.claims) {
        map.set(c.id, c);
      }
    }
    return map;
  }, [activeMessages]);

  const evidenceById = useMemo(() => {
    const map = new Map<string, Evidence>();
    for (const ev of activeEvidence) {
      map.set(ev.id, ev);
    }
    return map;
  }, [activeEvidence]);

  const activeTickerLabel =
    events.length > 0 ? ticker.trim().toUpperCase() : selectedDebate?.ticker ?? ticker.trim().toUpperCase();

  const currentRound = useMemo(() => {
    const roundEvents = events.filter((e) => e.event === 'round');
    if (roundEvents.length > 0) {
      return (roundEvents[roundEvents.length - 1].data as { n: number }).n;
    }
    return activeMessages.length > 0
      ? Math.max(...activeMessages.map((m) => m.round))
      : 0;
  }, [activeMessages, events]);

  const verdictSummaryText = activeVerdict
    ? `${activeVerdict.rationale ? `${activeVerdict.rationale} ` : ''}Judge stance is ${activeVerdict.stance} with informational probability ${Math.round(
        activeVerdict.probability * 100
      )}%. What would change the verdict: ${activeVerdict.change_my_mind.join('; ')}.`
    : '';

  const { t } = useT();
  const { tr } = useTranslatedMap([
    ...activeMessages.map((m) => m.text),
    ...(activeVerdict ? activeVerdict.change_my_mind : []),
  ]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-accent">
            {t('debate.eyebrow')}
          </p>
          <h1 className="mt-1 font-display text-3xl tracking-tight text-ink sm:text-4xl">
            {t('debate.title')}
          </h1>
          <p className="mt-1 text-xs text-muted">
            Bull, Bear, and Neutral debate across 2 rebuttal rounds before the Judge issues a
            verdict. Every claim is verified by code.
          </p>
        </div>
        <Badge
          variant={isStreaming ? 'live' : activeVerdict ? 'verified' : 'neutral'}
          label={
            isStreaming
              ? `Streaming Round ${currentRound}`
              : activeVerdict
                ? `Completed · ${activeMessages.length} arguments`
                : `SSE: ${sseStatus}`
          }
          size="md"
        />
      </div>

      <DisclaimerBanner compact />

      {/* Debate Launcher */}
      <Card
        title="Start New Debate"
        subtitle="Choose Company Thesis or Claim / Misconception Check mode"
      >
        <form onSubmit={handleStartDebate} className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setMode('thesis')}
              className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold transition ${
                mode === 'thesis'
                  ? 'border-forest bg-forest text-white'
                  : 'border-border bg-surface-soft text-ink hover:bg-cream'
              }`}
            >
              Company Thesis
            </button>
            <button
              type="button"
              onClick={() => setMode('claim_check')}
              className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold transition ${
                mode === 'claim_check'
                  ? 'border-forest bg-forest text-white'
                  : 'border-border bg-surface-soft text-ink hover:bg-cream'
              }`}
            >
              Claim / Misconception Check
            </button>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-12">
            <div className="sm:col-span-4">
              <label htmlFor="debate-ticker" className="mb-1 block text-xs font-medium text-ink">
                Company Ticker or Name
              </label>
              <input
                id="debate-ticker"
                type="text"
                value={ticker}
                onChange={(e) => setTicker(e.target.value)}
                placeholder="HDFCBANK.NS or SBIN.NS"
                className="w-full rounded-xl border border-border bg-surface-soft px-3 py-2 text-xs text-ink sm:text-sm"
              />
              <div className="mt-1.5 flex flex-wrap gap-1">
                {['RELIANCE.NS', 'HDFCBANK.NS', 'INFY.NS', 'SBIN.NS', 'TCS.NS'].map((sym) => (
                  <button
                    key={sym}
                    type="button"
                    onClick={() => setTicker(sym)}
                    className={`rounded-full border px-2 py-0.5 text-[10px] font-medium transition ${
                      ticker.trim().toUpperCase() === sym
                        ? 'border-forest bg-forest text-white'
                        : 'border-border bg-surface text-muted hover:text-ink'
                    }`}
                  >
                    {sym.replace('.NS', '')}
                  </button>
                ))}
              </div>
            </div>

            {mode === 'claim_check' && (
              <div className="sm:col-span-8">
                <label htmlFor="debate-claim" className="mb-1 block text-xs font-medium text-ink">
                  Claim to Fact-Check
                </label>
                <input
                  id="debate-claim"
                  type="text"
                  required
                  value={claimText}
                  onChange={(e) => setClaimText(e.target.value)}
                  placeholder="Enter claim or rumour to verify..."
                  className="w-full rounded-xl border border-border bg-surface-soft px-3 py-2 text-xs text-ink sm:text-sm"
                />
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {isStreaming ? (
              <button
                type="button"
                onClick={stop}
                className="inline-flex items-center gap-1.5 rounded-full border border-pastel-rose-border bg-pastel-rose px-4 py-2 text-xs font-semibold text-pastel-rose-text"
              >
                <Square className="h-3.5 w-3.5" aria-hidden />
                <span>{t('debate.stop')}</span>
              </button>
            ) : (
              <button
                type="submit"
                className="inline-flex items-center gap-1.5 rounded-full bg-forest px-4 py-2 text-xs font-semibold text-white transition hover:bg-forest-hover"
              >
                <Play className="h-3.5 w-3.5" aria-hidden />
                <span>{t('debate.launch')}</span>
              </button>
            )}
          </div>
        </form>
      </Card>

      {(error || sseError) && <ErrorState message={error || sseError || 'Debate stream error'} />}

      {/* Debate Body + History */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Transcript & Verdict */}
        <div className="space-y-5 lg:col-span-8">
          {activeMessages.length === 0 && !isStreaming ? (
            <EmptyState
              icon={<Scale className="h-5 w-5" aria-hidden />}
              title="No active debate messages"
              description="Launch a debate above or select a previous debate from the history panel."
            />
          ) : (
            <Card
              title={`Transcript${
                selectedDebate ? ` · ${selectedDebate.ticker}` : ` · ${ticker.toUpperCase()}`
              }`}
              subtitle={`Round ${currentRound || 1} of 2 · Every argument cites verified evidence`}
            >
              <div className="space-y-4">
                {activeMessages.map((msg) => (
                  <div
                    key={msg.id}
                    className={`rounded-xl border p-4 ${
                      msg.flagged || msg.verified_ratio < 1
                        ? 'border-pastel-rose-border bg-pastel-rose/35'
                        : 'border-border bg-surface-soft'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2.5">
                        <AgentAvatar
                          agent={msg.agent}
                          showLabel
                          active={isStreaming && msg === activeMessages[activeMessages.length - 1]}
                        />
                        <span className="rounded-full border border-border bg-surface px-2 py-0.5 text-[11px] font-medium text-muted">
                          Round {msg.round}
                        </span>
                      </div>
                      <Badge
                        variant={msg.verified_ratio >= 1 && !msg.flagged ? 'verified' : 'flagged'}
                        label={`${Math.round(msg.verified_ratio * 100)}% Verified`}
                      />
                    </div>

                    <p className="mt-3 text-xs leading-relaxed text-ink sm:text-sm">
                      {cleanDebateText(msg.text)}
                    </p>

                    {msg.claims.length > 0 && (
                      <div className="mt-3 flex flex-wrap gap-1.5">
                        {msg.claims.map((clm, cIdx) => (
                          <CitationChip
                            key={clm.id}
                            claim={clm}
                            evidence={activeEvidence}
                            label={`R${msg.round}·C${cIdx + 1}`}
                          />
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </Card>
          )}

          {/* Formatted Debate Outcome Report & Judge Verdict Card */}
          {activeVerdict && (
            <Card
              tone="sky"
              title="Judge Verdict"
              subtitle={`Formatted Debate Summary Report (${activeTickerLabel}) — Forecast Engine remains the quantitative source of truth`}
              action={<AgentAvatar agent="judge" showLabel size="md" />}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge
                    variant={
                      activeVerdict.stance === 'favourable'
                        ? 'verified'
                        : activeVerdict.stance === 'unfavourable'
                          ? 'flagged'
                          : 'unverified'
                    }
                    label={`Verdict: ${activeVerdict.stance.toUpperCase()}`}
                    size="md"
                  />
                  <span className="rounded-full border border-border bg-surface px-3 py-1 text-xs font-semibold tabular-nums text-forest">
                    Informational View: {Math.round(activeVerdict.probability * 100)}%
                  </span>
                </div>
                {activePlatforms.length > 0 && (
                  <span className="inline-flex items-center gap-1 text-[11px] font-medium text-muted">
                    <CheckCircle2 className="h-3.5 w-3.5 text-forest" aria-hidden />
                    {activePlatforms.length} live platforms cross-checked
                  </span>
                )}
              </div>

              {activeVerdict.rationale && (
                <div className="mt-3 rounded-xl border border-border bg-surface p-3.5">
                  <h4 className="text-[11px] font-semibold uppercase tracking-wider text-forest">
                    Executive Synthesis
                  </h4>
                  <p className="mt-1 text-xs leading-relaxed text-ink sm:text-sm">
                    {cleanDebateText(activeVerdict.rationale)}
                  </p>
                </div>
              )}

              <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div className="rounded-xl border border-pastel-mint-border bg-surface p-3.5">
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-pastel-mint-text">
                    Supporting Evidence (Bull Case)
                  </h4>
                  {activeVerdict.for.length > 0 ? (
                    <ul className="mt-2 space-y-2 text-xs text-ink">
                      {activeVerdict.for.map((cid, idx) => {
                        const clm = claimById.get(cid);
                        const ev =
                          clm && clm.evidence_ids.length > 0
                            ? evidenceById.get(clm.evidence_ids[0])
                            : undefined;
                        return (
                          <li key={cid} className="rounded-lg border border-border/70 bg-surface-soft p-2">
                            <div className="flex items-start gap-2">
                              <span className="mt-0.5 shrink-0 rounded bg-pastel-mint px-1.5 py-0.5 text-[10px] font-semibold text-pastel-mint-text">
                                #{idx + 1}
                              </span>
                              <div className="min-w-0 flex-1">
                                <p className="leading-snug text-ink">
                                  {clm ? clm.text : `Verified claim reference (${cid.slice(0, 8)})`}
                                </p>
                                {ev && (
                                  <p className="mt-1 text-[10px] text-muted">
                                    Source: <span className="font-medium text-ink">{ev.title}</span>
                                  </p>
                                )}
                              </div>
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  ) : (
                    <p className="mt-1.5 text-xs italic text-muted">
                      No verified supporting claims cited.
                    </p>
                  )}
                </div>

                <div className="rounded-xl border border-pastel-rose-border bg-surface p-3.5">
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-pastel-rose-text">
                    Counter-Evidence & Risks (Bear Case)
                  </h4>
                  {activeVerdict.against.length > 0 ? (
                    <ul className="mt-2 space-y-2 text-xs text-ink">
                      {activeVerdict.against.map((cid, idx) => {
                        const clm = claimById.get(cid);
                        const ev =
                          clm && clm.evidence_ids.length > 0
                            ? evidenceById.get(clm.evidence_ids[0])
                            : undefined;
                        return (
                          <li key={cid} className="rounded-lg border border-border/70 bg-surface-soft p-2">
                            <div className="flex items-start gap-2">
                              <span className="mt-0.5 shrink-0 rounded bg-pastel-rose px-1.5 py-0.5 text-[10px] font-semibold text-pastel-rose-text">
                                #{idx + 1}
                              </span>
                              <div className="min-w-0 flex-1">
                                <p className="leading-snug text-ink">
                                  {clm ? clm.text : `Verified risk reference (${cid.slice(0, 8)})`}
                                </p>
                                {ev && (
                                  <p className="mt-1 text-[10px] text-muted">
                                    Source: <span className="font-medium text-ink">{ev.title}</span>
                                  </p>
                                )}
                              </div>
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  ) : (
                    <p className="mt-1.5 text-xs italic text-muted">
                      No verified counter-claims cited.
                    </p>
                  )}
                </div>
              </div>

              <div className="mt-4 rounded-xl border border-border bg-surface p-3.5">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-forest">
                  What Would Change My Mind
                </h4>
                <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-ink sm:text-sm">
                  {activeVerdict.change_my_mind.map((item, idx) => (
                    <li key={idx}>{tr(item)}</li>
                  ))}
                </ul>
              </div>
            </Card>
          )}

          {(activePlatforms.length > 0 || activeEvidence.length > 0) && (
            <Card
              title="Cross-Checked Web Platforms & Sources"
              subtitle="Live multi-platform verification sources inspected before generating agent turns"
              action={<Globe className="h-4 w-4 text-forest" aria-hidden />}
            >
              {activePlatforms.length > 0 && (
                <div className="mb-3 flex flex-wrap gap-1.5">
                  {activePlatforms.map((plat) => (
                    <span
                      key={plat}
                      className="rounded-full border border-pastel-mint-border bg-pastel-mint/60 px-2.5 py-0.5 text-[11px] font-medium text-pastel-mint-text"
                    >
                      {plat}
                    </span>
                  ))}
                </div>
              )}
              {activeEvidence.length > 0 && (
                <div className="space-y-2">
                  {activeEvidence.slice(0, 6).map((ev) => (
                    <div
                      key={ev.id}
                      className="rounded-xl border border-border bg-surface-soft p-3 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-ink">{ev.title}</span>
                        <span className="shrink-0 rounded-full border border-border bg-surface px-2 py-0.5 text-[10px] uppercase text-muted">
                          {ev.source_type}
                        </span>
                      </div>
                      <p className="mt-1 text-[11px] text-muted">{ev.passage}</p>
                      {ev.url && (
                        <a
                          href={ev.url}
                          target="_blank"
                          rel="noreferrer"
                          className="mt-1.5 inline-flex items-center gap-1 text-[11px] font-medium text-forest hover:underline"
                        >
                          <span>{ev.url}</span>
                          <ExternalLink className="h-3 w-3" aria-hidden />
                        </a>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </Card>
          )}

          {verdictSummaryText && (
            <ExplainerPanel title="Explain Judge Verdict" sourceText={verdictSummaryText} />
          )}
        </div>

        {/* History Sidebar */}
        <div className="lg:col-span-4">
          {loadingHistory ? (
            <SkeletonCard lines={4} />
          ) : (
            <Card
              title="Debate History"
              subtitle="Re-open saved debates"
              action={<History className="h-4 w-4 text-muted" aria-hidden />}
            >
              {history.length === 0 ? (
                <EmptyState
                  title="No saved debates"
                  description="Completed debates will appear here."
                />
              ) : (
                <div className="space-y-2.5">
                  {history.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => void handleOpenHistoryItem(item.id)}
                      className={`w-full rounded-xl border p-3 text-left transition ${
                        selectedDebate?.id === item.id
                          ? 'border-forest bg-pastel-mint/45'
                          : 'border-border bg-surface-soft hover:bg-cream'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-ink">{item.ticker}</span>
                        <span className="rounded-full border border-border bg-surface px-2 py-0.5 text-[10px] font-medium uppercase text-muted">
                          {item.mode}
                        </span>
                      </div>
                      {item.claim_text && (
                        <p className="mt-1 truncate text-[11px] text-muted">{item.claim_text}</p>
                      )}
                      <div className="mt-1.5 flex items-center justify-between text-[11px] text-muted">
                        <span>{item.verdict ? `Verdict: ${item.verdict.stance}` : 'In progress'}</span>
                        <span>{formatIstTime(item.created_at)}</span>
                      </div>
                    </button>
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

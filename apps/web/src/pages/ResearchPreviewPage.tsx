import React, { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Play, Square } from 'lucide-react';
import {
  AgentAvatar,
  Badge,
  Card,
  CitationChip,
  DisclaimerBanner,
  EmptyState,
  ErrorState,
  SkeletonCard,
} from '@/components/ui';
import { useSseStream } from '@/hooks/useSseStream';
import { api, IS_MOCK_MODE } from '@/lib/api';
import { ReportBullet, ResearchReportResponse } from '@/types/api';

export const ResearchPreviewPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const ticker = searchParams.get('ticker') || 'RELIANCE.NS';

  const [report, setReport] = useState<ResearchReportResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const { status, events, isStreaming, start, stop } = useSseStream({
    onEvent: (evt) => {
      if (evt.event === 'done') {
        const data = evt.data as { report_id?: string };
        if (data?.report_id) {
          void api
            .getResearchReport(data.report_id)
            .then((res) => {
              setReport(res);
              setError(null);
            })
            .catch(() => {
              // Keep existing report if fetch fails
            });
        }
      }
    },
  });

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);

    const load = async () => {
      if (IS_MOCK_MODE) {
        return api.getResearchReport();
      }
      const list = await api.listResearchReports(ticker);
      if (list.length > 0) {
        return api.getResearchReport(list[0].id);
      }
      return null;
    };

    load()
      .then((res) => {
        if (active) setReport(res);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : 'Unable to load report');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [ticker]);

  const handleRunStream = () => {
    start({
      path: `/research/${encodeURIComponent(ticker)}`,
      method: 'POST',
      mockKind: 'research',
    });
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-accent">
            AI Research Desk · Phase 1 Mock Preview
          </p>
          <h1 className="mt-1 font-display text-3xl tracking-tight text-ink sm:text-4xl">
            {ticker}
          </h1>
        </div>

        <div className="flex items-center gap-2">
          {isStreaming ? (
            <button
              type="button"
              onClick={stop}
              className="inline-flex items-center gap-1.5 rounded-full border border-pastel-rose-border bg-pastel-rose px-4 py-2 text-xs font-semibold text-pastel-rose-text"
            >
              <Square className="h-3.5 w-3.5" aria-hidden />
              <span>Stop Stream</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={handleRunStream}
              className="inline-flex items-center gap-1.5 rounded-full bg-forest px-4 py-2 text-xs font-semibold text-white transition hover:bg-forest-hover"
            >
              <Play className="h-3.5 w-3.5" aria-hidden />
              <span>Replay Research SSE Stream</span>
            </button>
          )}
        </div>
      </div>

      <DisclaimerBanner />

      {events.length > 0 && (
        <Card
          tone="mint"
          title="Live Research SSE Progress"
          subtitle={`Connection state: ${status}`}
          action={<AgentAvatar agent="research" showLabel active={isStreaming} />}
        >
          <div className="space-y-2">
            {events.map((evt, idx) => (
              <div
                key={`${evt.id ?? idx}-${evt.event}`}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-pastel-mint-border bg-surface px-3 py-2 text-xs"
              >
                <span className="font-mono font-semibold text-forest">{evt.event}</span>
                <span className="truncate text-ink">{JSON.stringify(evt.data)}</span>
              </div>
            ))}
          </div>
        </Card>
      )}

      {loading ? (
        <SkeletonCard lines={6} />
      ) : error ? (
        <ErrorState message={error} />
      ) : !report ? (
        <EmptyState
          title={`No research report stored yet for ${ticker}`}
          description="Run the Research SSE Stream above to gather live evidence, run Shield scans, verify citations, and compile a report."
        />
      ) : (
        <Card
            title={`${report.company_name} (${report.ticker})`}
            subtitle={`Verified ${report.verified_claims} of ${report.total_claims} claims · Phase 2 adds full live statements & charts`}
            action={<Badge variant="verified" label={`Citation Score ${report.citation_score}%`} size="md" />}
          >
            <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
              {(Object.entries(report.sections) as Array<[string, ReportBullet[]]>).map(
                ([sectionName, bullets]) => (
                <div key={sectionName} className="rounded-xl border border-border bg-surface-soft p-4">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-forest">
                    {sectionName}
                  </h3>
                  <ul className="mt-2.5 space-y-2 text-sm text-ink">
                    {bullets.map((bullet, idx) => (
                      <li key={idx} className="leading-relaxed">
                        {bullet.text}{' '}
                        <span className="inline-flex flex-wrap gap-1">
                          {bullet.claim_ids.map((cid) => {
                            const claim = report.claims.find((c) => c.id === cid);
                            return claim ? (
                              <CitationChip
                                key={cid}
                                claim={claim}
                                evidence={report.evidence}
                                label={cid.toUpperCase()}
                              />
                            ) : null;
                          })}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </Card>
      )}
    </div>
  );
};

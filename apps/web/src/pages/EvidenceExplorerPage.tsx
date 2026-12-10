import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ExternalLink, FileText, Filter, Search } from 'lucide-react';
import {
  Badge,
  Card,
  DisclaimerBanner,
  EmptyState,
  ErrorState,
  GlossaryTerm,
  SkeletonCard,
  StatTile,
} from '@/components/ui';
import { api } from '@/lib/api';
import { formatIstTime } from '@/lib/format';
import { useT, useTranslatedMap } from '@/lib/i18n';
import { EvidenceExplorerRow, ResearchSummaryItem } from '@/types/api';

export const EvidenceExplorerPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialReportId = searchParams.get('report_id') || '';

  const [reports, setReports] = useState<ResearchSummaryItem[]>([]);
  const [rows, setRows] = useState<EvidenceExplorerRow[]>([]);
  const [reportFilter, setReportFilter] = useState(initialReportId);
  const [statusFilter, setStatusFilter] = useState<'all' | 'verified' | 'unverified'>('all');
  const [typeFilter, setTypeFilter] = useState<'all' | 'fact' | 'computed' | 'inference'>('all');
  const [searchText, setSearchText] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadEvidence = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [repList, claimsRows] = await Promise.all([
        api.listResearchReports(),
        api.getEvidenceClaims({
          reportId: reportFilter || undefined,
          status: statusFilter === 'all' ? undefined : statusFilter,
        }),
      ]);
      setReports(repList);
      setRows(claimsRows);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load evidence claims.');
    } finally {
      setLoading(false);
    }
  }, [reportFilter, statusFilter]);

  useEffect(() => {
    void loadEvidence();
  }, [loadEvidence]);

  const filteredRows = useMemo(() => {
    const q = searchText.trim().toLowerCase();
    return rows.filter((row) => {
      if (typeFilter !== 'all' && row.claim.type !== typeFilter) return false;
      if (!q) return true;
      return (
        row.claim.text.toLowerCase().includes(q) ||
        row.ticker.toLowerCase().includes(q) ||
        row.evidence.some(
          (ev) =>
            ev.passage.toLowerCase().includes(q) || ev.title.toLowerCase().includes(q)
        )
      );
    });
  }, [rows, searchText, typeFilter]);

  const stats = useMemo(() => {
    const total = filteredRows.length;
    const verified = filteredRows.filter((r) => r.claim.status === 'verified').length;
    const unverified = total - verified;
    const accuracy = total > 0 ? Number(((verified / total) * 100).toFixed(1)) : 0;
    return { total, verified, unverified, accuracy };
  }, [filteredRows]);

  const handleReportChange = (nextId: string) => {
    setReportFilter(nextId);
    if (nextId) {
      setSearchParams({ report_id: nextId });
    } else {
      setSearchParams({});
    }
  };

  const { t } = useT();
  const { tr } = useTranslatedMap([
    ...filteredRows.map((r) => r.claim.text),
    ...filteredRows.flatMap((r) => r.evidence.map((e) => e.passage)),
  ]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-accent">
            {t('evidence.eyebrow')}
          </p>
          <h1 className="mt-1 font-display text-3xl tracking-tight text-ink sm:text-4xl">
            {t('evidence.title')}
          </h1>
          <p className="mt-1 text-xs text-muted">
            Inspect verbatim passages (&le;300 chars), document types, and deterministic{' '}
            <GlossaryTerm term="Citation score" /> verification.
          </p>
        </div>
      </div>

      <DisclaimerBanner compact />

      {/* Citation Accuracy Summary Tiles */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <StatTile
          label={t('evidence.accuracy')}
          value={`${stats.accuracy}%`}
          delta={`${stats.verified} / ${stats.total} verified`}
          deltaPct={stats.accuracy >= 80 ? 1 : 0}
          badge={<Badge variant={stats.accuracy >= 80 ? 'verified' : 'unverified'} />}
        />
        <StatTile
          label={t('evidence.verified')}
          value={String(stats.verified)}
          subtitle="Passed deterministic passage / formula checks"
          badge={<Badge variant="verified" />}
        />
        <StatTile
          label={t('evidence.unverified')}
          value={String(stats.unverified)}
          subtitle="Excluded from report bodies; surfaced here for audit"
          badge={<Badge variant="unverified" />}
        />
      </div>

      {/* Filters */}
      <Card padding="sm">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 text-xs font-medium text-muted">
              <Filter className="h-3.5 w-3.5" aria-hidden />
              <span>Filter:</span>
            </span>

            <select
              aria-label="Filter by research report"
              value={reportFilter}
              onChange={(e) => handleReportChange(e.target.value)}
              className="rounded-full border border-border bg-surface-soft px-3 py-1.5 text-xs text-ink"
            >
              <option value="">All Reports</option>
              {reports.map((rep) => (
                <option key={rep.id} value={rep.id}>
                  {rep.ticker} · {rep.citation_score.toFixed(0)}% ({rep.id.slice(0, 12)})
                </option>
              ))}
            </select>

            <div className="inline-flex rounded-full border border-border bg-surface-soft p-0.5">
              {(['all', 'verified', 'unverified'] as const).map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => setStatusFilter(st)}
                  className={`rounded-full px-3 py-1 text-xs font-medium capitalize transition ${
                    statusFilter === st
                      ? 'bg-forest text-white'
                      : 'text-muted hover:text-ink'
                  }`}
                >
                  {st}
                </button>
              ))}
            </div>

            <div className="inline-flex rounded-full border border-border bg-surface-soft p-0.5">
              {(['all', 'fact', 'computed', 'inference'] as const).map((tp) => (
                <button
                  key={tp}
                  type="button"
                  onClick={() => setTypeFilter(tp)}
                  className={`rounded-full px-2.5 py-1 text-xs font-medium capitalize transition ${
                    typeFilter === tp
                      ? 'bg-forest text-white'
                      : 'text-muted hover:text-ink'
                  }`}
                >
                  {tp}
                </button>
              ))}
            </div>
          </div>

          <div className="relative w-full lg:w-64">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted"
              aria-hidden
            />
            <input
              type="search"
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder="Search claim or passage..."
              aria-label="Search evidence claims"
              className="w-full rounded-full border border-border bg-surface-soft py-1.5 pl-8 pr-3 text-xs text-ink placeholder:text-muted focus:border-forest focus:outline-none"
            />
          </div>
        </div>
      </Card>

      {error && <ErrorState message={error} onRetry={() => void loadEvidence()} />}

      {loading ? (
        <SkeletonCard lines={6} />
      ) : filteredRows.length === 0 ? (
        <EmptyState
          title="No matching claims or evidence"
          description="Try clearing the report/status filter or generate a research report first."
        />
      ) : (
        <div className="space-y-4">
          {filteredRows.map(({ report_id, ticker, claim, evidence }) => {
            const isVerified = claim.status === 'verified';
            return (
              <Card
                key={`${report_id}-${claim.id}`}
                tone={isVerified ? 'default' : 'sand'}
                padding="md"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant={isVerified ? 'verified' : 'unverified'} />
                    <span className="rounded-full border border-border bg-surface-soft px-2.5 py-0.5 text-[11px] font-semibold uppercase text-forest">
                      {claim.type}
                    </span>
                    <span className="font-mono text-xs font-medium text-muted">
                      {ticker} · {claim.id}
                    </span>
                  </div>
                  <span className="font-mono text-[11px] text-muted">Report: {report_id}</span>
                </div>

                <p
                  className={`mt-3 text-sm font-medium leading-relaxed ${
                    isVerified ? 'text-ink' : 'text-muted'
                  }`}
                >
                  {tr(claim.text)}
                </p>

                {claim.formula && (
                  <p className="mt-2 inline-block rounded-lg border border-border bg-cream px-2.5 py-1 font-mono text-xs text-forest">
                    Recomputed formula: {claim.formula}
                  </p>
                )}

                {claim.supports.length > 0 && (
                  <p className="mt-2 text-xs text-muted">
                    Supports verified claim IDs: {claim.supports.join(', ')}
                  </p>
                )}

                {evidence.length > 0 ? (
                  <div className="mt-4 space-y-2.5 border-t border-border pt-3">
                    {evidence.map((ev) => (
                      <div
                        key={ev.id}
                        className="rounded-xl border border-border bg-surface-soft p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2 font-semibold text-ink">
                            <FileText className="h-3.5 w-3.5 shrink-0 text-forest" aria-hidden />
                            <span>{ev.title}</span>
                          </div>
                          <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted">
                            <span className="rounded-full border border-border bg-surface px-2 py-0.5 uppercase">
                              {ev.source_type}
                            </span>
                            {ev.page !== null && <span>Page {ev.page}</span>}
                            <span>{formatIstTime(ev.retrieved_at)}</span>
                          </div>
                        </div>

                        <blockquote className="mt-2 rounded-lg border-l-2 border-accent bg-surface px-3 py-2 text-xs leading-relaxed text-ink">
                          “{tr(ev.passage)}”
                        </blockquote>

                        {ev.url && (
                          <a
                            href={ev.url}
                            target="_blank"
                            rel="noreferrer"
                            className="mt-2 inline-flex items-center gap-1 font-semibold text-forest hover:underline"
                          >
                            <span>Open original source</span>
                            <ExternalLink className="h-3 w-3" aria-hidden />
                          </a>
                        )}
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="mt-3 border-t border-border pt-2.5 text-xs text-muted">
                    No verbatim source passage linked; excluded from report body until verified.
                  </p>
                )}
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
};

import React, { useState } from 'react';
import { AlertTriangle, CheckCircle2, ExternalLink, FileText, X } from 'lucide-react';
import { Claim, Evidence } from '@/types/api';
import { Badge } from './Badge';

export interface CitationChipProps {
  claim: Claim;
  evidence?: Evidence[];
  label?: string;
  onSelect?: (claim: Claim) => void;
}

export const CitationChip: React.FC<CitationChipProps> = ({
  claim,
  evidence = [],
  label,
  onSelect,
}) => {
  const [open, setOpen] = useState(false);
  const isVerified = claim.status === 'verified';
  const chipLabel = label ?? claim.id.toUpperCase();
  const linkedEvidence = evidence.filter((ev) => claim.evidence_ids.includes(ev.id));

  const chipStyle = isVerified
    ? 'bg-pastel-mint text-pastel-mint-text border-pastel-mint-border hover:bg-pastel-mint/80'
    : 'bg-pastel-sand text-pastel-sand-text border-pastel-sand-border hover:bg-pastel-sand/80';

  const handleToggle = () => {
    setOpen((prev) => !prev);
    onSelect?.(claim);
  };

  return (
    <span className="relative inline-block align-baseline">
      <button
        type="button"
        onClick={handleToggle}
        aria-expanded={open}
        className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold transition ${chipStyle}`}
      >
        {isVerified ? (
          <CheckCircle2 className="h-3 w-3 shrink-0" aria-hidden />
        ) : (
          <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden />
        )}
        <span>{chipLabel}</span>
      </button>

      {open && (
        <div
          role="dialog"
          aria-label={`Citation details for ${chipLabel}`}
          className="fixed inset-x-4 bottom-20 z-50 rounded-card border border-border-strong bg-surface p-4 shadow-elevated sm:absolute sm:inset-x-auto sm:bottom-auto sm:left-0 sm:top-full sm:mt-2 sm:w-80"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-2">
              <Badge variant={isVerified ? 'verified' : 'unverified'} />
              <span className="text-xs font-medium uppercase text-muted">{claim.type}</span>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="rounded-md p-1 text-muted hover:bg-cream hover:text-ink"
              aria-label="Close citation popover"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>

          <p className="mt-2 text-xs font-medium text-ink">{claim.text}</p>

          {claim.formula && (
            <p className="mt-1.5 rounded bg-cream px-2 py-1 font-mono text-[11px] text-forest">
              Formula: {claim.formula}
            </p>
          )}

          {linkedEvidence.length > 0 ? (
            <div className="mt-3 space-y-2 border-t border-border pt-2.5">
              {linkedEvidence.map((ev) => (
                <div key={ev.id} className="text-xs">
                  <div className="flex items-center justify-between gap-2 text-muted">
                    <span className="inline-flex items-center gap-1 font-medium text-ink">
                      <FileText className="h-3 w-3 shrink-0 text-forest" aria-hidden />
                      <span className="truncate">{ev.title}</span>
                    </span>
                    {ev.page !== null && <span className="shrink-0">p.{ev.page}</span>}
                  </div>
                  <blockquote className="mt-1 rounded-md border-l-2 border-accent bg-surface-soft px-2.5 py-1.5 text-[11px] leading-relaxed text-ink">
                    “{ev.passage}”
                  </blockquote>
                  {ev.url && (
                    <a
                      href={ev.url}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium text-forest hover:underline"
                    >
                      <span>View source ({ev.source_type})</span>
                      <ExternalLink className="h-3 w-3" aria-hidden />
                    </a>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <p className="mt-2.5 border-t border-border pt-2 text-[11px] text-muted">
              No direct verbatim evidence passage linked; treated as unverified in reports.
            </p>
          )}
        </div>
      )}
    </span>
  );
};

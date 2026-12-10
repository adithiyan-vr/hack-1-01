import React, { useEffect, useState } from 'react';
import { BookOpen, X } from 'lucide-react';
import { useOptionalPreferences } from '@/lib/preferences';

export interface GlossaryTermProps {
  term: string;
  label?: string;
}

export const GlossaryTerm: React.FC<GlossaryTermProps> = ({ term, label }) => {
  const { language, getCachedGlossary } = useOptionalPreferences();
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [definition, setDefinition] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    let active = true;
    setLoading(true);
    getCachedGlossary(term)
      .then((entry) => {
        if (active) setDefinition(entry.definition);
      })
      .catch(() => {
        if (active) setDefinition(`${term}: financial definition temporarily unavailable.`);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [getCachedGlossary, language, open, term]);

  const handleToggle = () => {
    setOpen((prev) => !prev);
  };

  return (
    <span className="relative inline-block align-baseline">
      <button
        type="button"
        onClick={() => void handleToggle()}
        aria-expanded={open}
        className="inline-flex items-center gap-1 border-b border-dashed border-forest/60 font-medium text-forest transition hover:text-accent"
      >
        <span>{label ?? term}</span>
        <BookOpen className="h-3 w-3 shrink-0 opacity-75" aria-hidden />
      </button>

      {open && (
        <div
          role="tooltip"
          className="fixed inset-x-4 bottom-20 z-50 rounded-card border border-border-strong bg-surface p-3.5 text-left shadow-elevated sm:absolute sm:inset-x-auto sm:bottom-auto sm:left-0 sm:top-full sm:mt-2 sm:w-72"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-forest">
              {term} ({language.toUpperCase()})
            </span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="rounded p-0.5 text-muted hover:bg-cream hover:text-ink"
              aria-label={`Close ${term} tooltip`}
            >
              <X className="h-3.5 w-3.5" aria-hidden />
            </button>
          </div>
          <p className="mt-1.5 text-xs leading-relaxed text-ink">
            {loading ? 'Loading plain-language glossary...' : definition}
          </p>
        </div>
      )}
    </span>
  );
};

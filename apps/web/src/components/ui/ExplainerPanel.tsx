import React, { useEffect, useState } from 'react';
import { Languages, Sparkles } from 'lucide-react';
import { api } from '@/lib/api';
import { useT } from '@/lib/i18n';
import { useOptionalPreferences } from '@/lib/preferences';
import { SupportedLanguage } from '@/types/api';
import { Badge } from './Badge';
import { Card } from './Card';
import { Skeleton } from './Skeleton';

export interface ExplainerPanelProps {
  sourceText: string;
  title?: string;
}

const LANG_LABELS: Record<SupportedLanguage, string> = {
  en: 'English',
  hi: 'हिन्दी (Hindi)',
  ml: 'മലയാളം (Malayalam)',
};

export const ExplainerPanel: React.FC<ExplainerPanelProps> = ({
  sourceText,
  title,
}) => {
  const { language, setLanguage, explainLikeNew, setExplainLikeNew } = useOptionalPreferences();
  const { t } = useT();
  const [explained, setExplained] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const shouldShowExplanation = explainLikeNew || language !== 'en';

  useEffect(() => {
    if (!shouldShowExplanation || !sourceText.trim()) {
      setExplained(null);
      return;
    }

    let active = true;
    setLoading(true);
    setError(null);

    api
      .explainText({ text: sourceText, language, level: 'new' })
      .then((res) => {
        if (active) setExplained(res.explained_text);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : 'Explainer failed; showing original text.');
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [shouldShowExplanation, language, sourceText]);

  return (
    <Card
      tone="sky"
      padding="sm"
      title={title ?? t('common.explainTitle')}
      subtitle={t('common.explainSubtitle')}
      action={
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-full border border-border bg-surface p-0.5">
            {(['en', 'hi', 'ml'] as const).map((lang) => (
              <button
                key={lang}
                type="button"
                onClick={() => setLanguage(lang)}
                className={`rounded-full px-2.5 py-1 text-[11px] font-semibold uppercase transition ${
                  language === lang
                    ? 'bg-forest text-white'
                    : 'text-muted hover:text-ink'
                }`}
              >
                {lang}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => setExplainLikeNew(!explainLikeNew)}
            aria-pressed={explainLikeNew}
            aria-label={explainLikeNew ? "Explain like I'm new: ON" : "Explain like I'm new"}
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold transition ${
              explainLikeNew
                ? 'border-forest bg-forest text-white'
                : 'border-border bg-surface text-ink hover:bg-cream'
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" aria-hidden />
            <span>{explainLikeNew ? t('common.explainToggleOn') : t('common.explainToggleOff')}</span>
          </button>
        </div>
      }
    >
      {!shouldShowExplanation ? (
        <p className="text-xs text-muted">
          Turn on <strong className="text-ink">Explain like I&apos;m new</strong> or select{' '}
          <strong className="text-ink">HI / ML</strong> to translate jargon into{' '}
          {LANG_LABELS[language]} without changing any figures.
        </p>
      ) : loading ? (
        <div className="space-y-2">
          <Skeleton className="h-3.5 w-3/4" />
          <Skeleton className="h-3.5 w-1/2" />
        </div>
      ) : error ? (
        <p className="text-xs text-pastel-rose-text">{error}</p>
      ) : (
        <div className="space-y-2">
          <div className="flex items-center gap-2">
            <Badge variant="neutral" label={LANG_LABELS[language]} />
            <span className="inline-flex items-center gap-1 text-[11px] text-muted">
              <Languages className="h-3 w-3" aria-hidden />
              <span>{t('common.jargonSimplified')}</span>
            </span>
          </div>
          <p className="text-xs leading-relaxed text-ink sm:text-sm">{explained}</p>
        </div>
      )}
    </Card>
  );
};

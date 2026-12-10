import React from 'react';
import { ShieldAlert } from 'lucide-react';
import { useT } from '@/lib/i18n';

export interface DisclaimerBannerProps {
  extraNote?: string;
  compact?: boolean;
  className?: string;
}

export const DisclaimerBanner: React.FC<DisclaimerBannerProps> = ({
  extraNote,
  compact = false,
  className = '',
}) => {
  const { t } = useT();
  return (
    <div
      role="note"
      aria-label="Educational disclaimer"
      className={`flex items-start gap-2.5 rounded-xl border border-pastel-sand-border bg-pastel-sand/70 text-pastel-sand-text ${
        compact ? 'px-3 py-2 text-xs' : 'px-4 py-3 text-xs sm:text-sm'
      } ${className}`}
    >
      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <div className="min-w-0 leading-snug">
        <span className="font-semibold">{t('disclaimer.main')}</span>
        {extraNote && <span className="ml-1.5 opacity-90">{extraNote}</span>}
      </div>
    </div>
  );
};

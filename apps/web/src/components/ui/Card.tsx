import React from 'react';

export interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  title?: string;
  subtitle?: string;
  action?: React.ReactNode;
  tone?: 'default' | 'soft' | 'mint' | 'sand' | 'sky';
  padding?: 'sm' | 'md' | 'lg' | 'none';
}

const TONE_CLASS: Record<NonNullable<CardProps['tone']>, string> = {
  default: 'bg-surface border-border',
  soft: 'bg-surface-soft border-border',
  mint: 'bg-pastel-mint/55 border-pastel-mint-border',
  sand: 'bg-pastel-sand/55 border-pastel-sand-border',
  sky: 'bg-pastel-sky/55 border-pastel-sky-border',
};

const PAD_CLASS: Record<NonNullable<CardProps['padding']>, string> = {
  none: '',
  sm: 'p-4',
  md: 'p-5',
  lg: 'p-6',
};

export const Card: React.FC<CardProps> = ({
  title,
  subtitle,
  action,
  tone = 'default',
  padding = 'md',
  className = '',
  children,
  ...rest
}) => {
  return (
    <section
      className={`rounded-card border shadow-card transition-shadow ${TONE_CLASS[tone]} ${PAD_CLASS[padding]} ${className}`}
      {...rest}
    >
      {(title || subtitle || action) && (
        <header className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            {title && (
              <h2 className="font-serif text-lg font-medium tracking-tight text-ink">
                {title}
              </h2>
            )}
            {subtitle && <p className="mt-0.5 text-xs text-muted">{subtitle}</p>}
          </div>
          {action && <div className="shrink-0">{action}</div>}
        </header>
      )}
      {children}
    </section>
  );
};

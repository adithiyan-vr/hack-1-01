import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  History,
  Info,
  Radio,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';

export type BadgeVariant =
  | 'verified'
  | 'unverified'
  | 'flagged'
  | 'supported'
  | 'contradicted'
  | 'neutral'
  | 'live'
  | 'backtest'
  | 'cached';

export interface BadgeProps {
  variant: BadgeVariant;
  label?: string;
  size?: 'sm' | 'md';
  className?: string;
  title?: string;
}

const VARIANT_CONFIG: Record<
  BadgeVariant,
  {
    defaultLabel: string;
    classes: string;
    Icon: React.ComponentType<{ className?: string; 'aria-hidden'?: boolean }>;
  }
> = {
  verified: {
    defaultLabel: 'Verified',
    classes: 'bg-pastel-mint text-pastel-mint-text border-pastel-mint-border',
    Icon: CheckCircle2,
  },
  supported: {
    defaultLabel: 'Supported',
    classes: 'bg-pastel-mint text-pastel-mint-text border-pastel-mint-border',
    Icon: ShieldCheck,
  },
  unverified: {
    defaultLabel: 'Unverified',
    classes: 'bg-pastel-sand text-pastel-sand-text border-pastel-sand-border',
    Icon: AlertTriangle,
  },
  flagged: {
    defaultLabel: 'Flagged',
    classes: 'bg-pastel-rose text-pastel-rose-text border-pastel-rose-border',
    Icon: ShieldAlert,
  },
  contradicted: {
    defaultLabel: 'Contradicted',
    classes: 'bg-pastel-rose text-pastel-rose-text border-pastel-rose-border',
    Icon: ShieldAlert,
  },
  neutral: {
    defaultLabel: 'Info',
    classes: 'bg-pastel-sky text-pastel-sky-text border-pastel-sky-border',
    Icon: Info,
  },
  live: {
    defaultLabel: 'Live',
    classes: 'bg-pastel-mint text-pastel-mint-text border-pastel-mint-border',
    Icon: Radio,
  },
  backtest: {
    defaultLabel: 'Backtest',
    classes: 'bg-pastel-lavender text-pastel-lavender-text border-pastel-lavender-border',
    Icon: History,
  },
  cached: {
    defaultLabel: 'Cached',
    classes: 'bg-pastel-sand text-pastel-sand-text border-pastel-sand-border',
    Icon: Database,
  },
};

export const Badge: React.FC<BadgeProps> = ({
  variant,
  label,
  size = 'sm',
  className = '',
  title,
}) => {
  const cfg = VARIANT_CONFIG[variant];
  const { Icon } = cfg;
  const sizing = size === 'sm' ? 'px-2.5 py-0.5 text-xs gap-1' : 'px-3 py-1 text-xs font-medium gap-1.5';

  return (
    <span
      title={title}
      className={`inline-flex items-center rounded-full border font-medium whitespace-nowrap ${sizing} ${cfg.classes} ${className}`}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden />
      <span>{label ?? cfg.defaultLabel}</span>
    </span>
  );
};

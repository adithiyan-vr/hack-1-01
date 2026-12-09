import React from 'react';
import { Minus, TrendingDown, TrendingUp } from 'lucide-react';
import { Line, LineChart, ResponsiveContainer } from 'recharts';
import { getChartPalette } from '@/lib/tokens';

export interface StatTileProps {
  label: string;
  value: string;
  delta?: string;
  deltaPct?: number;
  subtitle?: string;
  sparkline?: number[];
  badge?: React.ReactNode;
  onClick?: () => void;
  className?: string;
}

export const StatTile: React.FC<StatTileProps> = ({
  label,
  value,
  delta,
  deltaPct,
  subtitle,
  sparkline,
  badge,
  onClick,
  className = '',
}) => {
  const palette = getChartPalette();
  const isPositive = deltaPct !== undefined ? deltaPct > 0 : false;
  const isNegative = deltaPct !== undefined ? deltaPct < 0 : false;

  const deltaStyle = isPositive
    ? 'bg-pastel-mint text-pastel-mint-text border-pastel-mint-border'
    : isNegative
      ? 'bg-pastel-rose text-pastel-rose-text border-pastel-rose-border'
      : 'bg-surface-soft text-muted border-border';

  const DeltaIcon = isPositive ? TrendingUp : isNegative ? TrendingDown : Minus;
  const strokeColor = isNegative ? palette.danger : palette.accent;

  const sparkData = sparkline?.map((val, idx) => ({ idx, val })) ?? [];

  const interactiveClass = onClick
    ? 'cursor-pointer hover:border-border-strong focus:outline-none focus:ring-2 focus:ring-accent/40'
    : '';

  return (
    <div
      role={onClick ? 'button' : undefined}
      tabIndex={onClick ? 0 : undefined}
      onClick={onClick}
      onKeyDown={
        onClick
          ? (e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                onClick();
              }
            }
          : undefined
      }
      className={`rounded-card border border-border bg-surface p-4 shadow-card transition ${interactiveClass} ${className}`}
    >
      <div className="flex items-start justify-between gap-2">
        <span className="text-xs font-medium uppercase tracking-wider text-muted">{label}</span>
        {badge}
      </div>

      <div className="mt-2 flex items-end justify-between gap-3">
        <div className="min-w-0">
          <div className="font-serif text-2xl font-medium tracking-tight text-ink tabular-nums sm:text-[1.75rem]">
            {value}
          </div>
          {delta && (
            <div className="mt-2 inline-flex items-center gap-1.5">
              <span
                className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium tabular-nums ${deltaStyle}`}
              >
                <DeltaIcon className="h-3 w-3 shrink-0" aria-hidden />
                <span>{delta}</span>
              </span>
            </div>
          )}
        </div>

        {sparkData.length > 1 && (
          <div className="h-12 w-24 shrink-0" aria-hidden="true">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={sparkData}>
                <Line
                  type="monotone"
                  dataKey="val"
                  stroke={strokeColor}
                  strokeWidth={2}
                  dot={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>

      {subtitle && <p className="mt-2.5 truncate text-xs text-muted">{subtitle}</p>}
    </div>
  );
};

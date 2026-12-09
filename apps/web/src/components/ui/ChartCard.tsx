import React from 'react';
import { Card } from './Card';
import { EmptyState } from './EmptyState';
import { ErrorState } from './ErrorState';
import { Skeleton } from './Skeleton';

export interface ChartCardProps {
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
  footer?: React.ReactNode;
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
  empty?: boolean;
  emptyTitle?: string;
  emptyDescription?: string;
  heightClass?: string;
  className?: string;
  children?: React.ReactNode;
}

export const ChartCard: React.FC<ChartCardProps> = ({
  title,
  subtitle,
  action,
  footer,
  loading = false,
  error = null,
  onRetry,
  empty = false,
  emptyTitle = 'No chart points yet',
  emptyDescription = 'Data points will appear here as soon as the market series loads.',
  heightClass = 'h-64',
  className = '',
  children,
}) => {
  return (
    <Card title={title} subtitle={subtitle} action={action} className={className}>
      {loading ? (
        <div className={`flex flex-col justify-between gap-3 ${heightClass}`}>
          <Skeleton className="h-full w-full rounded-xl" />
        </div>
      ) : error ? (
        <ErrorState message={error} onRetry={onRetry} />
      ) : empty ? (
        <EmptyState title={emptyTitle} description={emptyDescription} />
      ) : (
        <div className={`w-full ${heightClass}`}>{children}</div>
      )}

      {footer && (
        <footer className="mt-3 border-t border-border pt-2.5 text-[11px] text-muted">
          {footer}
        </footer>
      )}
    </Card>
  );
};

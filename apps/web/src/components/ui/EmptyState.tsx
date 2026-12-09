import React from 'react';
import { Inbox } from 'lucide-react';

export interface EmptyStateProps {
  title: string;
  description: string;
  icon?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}

export const EmptyState: React.FC<EmptyStateProps> = ({
  title,
  description,
  icon,
  action,
  className = '',
}) => {
  return (
    <div
      className={`flex flex-col items-center justify-center rounded-card border border-dashed border-border-strong bg-surface-soft px-6 py-10 text-center ${className}`}
    >
      <div className="flex h-11 w-11 items-center justify-center rounded-full bg-cream-deep text-forest">
        {icon ?? <Inbox className="h-5 w-5" aria-hidden />}
      </div>
      <h3 className="mt-3 font-serif text-lg font-medium text-ink">{title}</h3>
      <p className="mt-1 max-w-md text-xs leading-relaxed text-muted sm:text-sm">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
};

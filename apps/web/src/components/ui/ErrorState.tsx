import React from 'react';
import { AlertCircle, RefreshCw } from 'lucide-react';

export interface ErrorStateProps {
  title?: string;
  message: string;
  requestId?: string;
  onRetry?: () => void;
  className?: string;
}

export const ErrorState: React.FC<ErrorStateProps> = ({
  title = 'Unable to load data',
  message,
  requestId,
  onRetry,
  className = '',
}) => {
  return (
    <div
      role="alert"
      className={`flex flex-col items-start justify-between gap-4 rounded-card border border-pastel-rose-border bg-pastel-rose/55 p-5 sm:flex-row sm:items-center ${className}`}
    >
      <div className="flex items-start gap-3">
        <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-pastel-rose-text" aria-hidden />
        <div>
          <h3 className="text-sm font-semibold text-pastel-rose-text">{title}</h3>
          <p className="mt-0.5 text-xs text-ink">{message}</p>
          {requestId && (
            <p className="mt-1 font-mono text-[11px] text-muted">Request ID: {requestId}</p>
          )}
        </div>
      </div>

      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-pastel-rose-border bg-surface px-3.5 py-1.5 text-xs font-medium text-ink transition hover:bg-cream"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden />
          <span>Retry</span>
        </button>
      )}
    </div>
  );
};

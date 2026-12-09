import React from 'react';

export const Skeleton: React.FC<{ className?: string }> = ({ className = 'h-4 w-full' }) => (
  <div
    aria-hidden="true"
    className={`animate-pulse rounded-md bg-cream-deep ${className}`}
  />
);

export const SkeletonTile: React.FC = () => (
  <div className="rounded-card border border-border bg-surface p-4 shadow-card">
    <Skeleton className="h-3 w-24" />
    <Skeleton className="mt-3 h-8 w-36" />
    <Skeleton className="mt-3 h-5 w-20 rounded-full" />
    <Skeleton className="mt-3 h-3 w-40" />
  </div>
);

export const SkeletonCard: React.FC<{ lines?: number }> = ({ lines = 4 }) => (
  <div className="rounded-card border border-border bg-surface p-5 shadow-card">
    <Skeleton className="h-5 w-44" />
    <Skeleton className="mt-2 h-3 w-64" />
    <div className="mt-5 space-y-3">
      {Array.from({ length: lines }).map((_, idx) => (
        <Skeleton key={idx} className="h-4 w-full" />
      ))}
    </div>
  </div>
);

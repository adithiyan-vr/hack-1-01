import React from 'react';
import { Link } from 'react-router-dom';
import { Play } from 'lucide-react';
import { AgentAvatar, Badge, Card, DisclaimerBanner, EmptyState } from '@/components/ui';
import { useSseStream } from '@/hooks/useSseStream';
import { MockStreamKind } from '@/lib/sse';
import { AgentRole } from '@/types/api';

interface ModulePreviewPageProps {
  title: string;
  subtitle: string;
  agent: AgentRole;
  phaseNote: string;
  mockStreamKind?: MockStreamKind;
}

export const ModulePreviewPage: React.FC<ModulePreviewPageProps> = ({
  title,
  subtitle,
  agent,
  phaseNote,
  mockStreamKind,
}) => {
  const { status, events, isStreaming, start } = useSseStream();

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-accent">
            Phase 2 Workspace Route
          </p>
          <h1 className="mt-1 font-display text-3xl tracking-tight text-ink sm:text-4xl">
            {title}
          </h1>
          <p className="mt-1 text-sm text-muted">{subtitle}</p>
        </div>
        <AgentAvatar agent={agent} size="lg" showLabel active={isStreaming} />
      </div>

      <DisclaimerBanner compact />

      <Card
        title="Phase 1 Integration Status"
        subtitle={phaseNote}
        action={<Badge variant="neutral" label="Phase 2 Endpoint Ready" />}
      >
        {mockStreamKind ? (
          <div className="space-y-4">
            <button
              type="button"
              onClick={() =>
                start({
                  path: mockStreamKind === 'debate' ? '/debates/deb-hdfc-001/stream' : '/shock',
                  method: mockStreamKind === 'debate' ? 'GET' : 'POST',
                  mockKind: mockStreamKind,
                })
              }
              disabled={isStreaming}
              className="inline-flex items-center gap-1.5 rounded-full bg-forest px-4 py-2 text-xs font-semibold text-white hover:bg-forest-hover disabled:opacity-60"
            >
              <Play className="h-3.5 w-3.5" aria-hidden />
              <span>Replay {mockStreamKind} SSE stream ({status})</span>
            </button>

            {events.length > 0 && (
              <div className="space-y-2 rounded-xl border border-border bg-surface-soft p-3">
                {events.map((evt, idx) => (
                  <div key={idx} className="rounded-lg border border-border bg-surface p-2.5 text-xs">
                    <div className="font-mono font-semibold text-forest">event: {evt.event}</div>
                    <pre className="mt-1 overflow-x-auto font-mono text-[11px] text-ink">
                      {JSON.stringify(evt.data, null, 2)}
                    </pre>
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : (
          <EmptyState
            title={`${title} UI arrives in Phase 2`}
            description="Phase 1 scaffolding, API client contracts, design tokens, and auth guards are active."
            action={
              <Link
                to="/components"
                className="inline-flex items-center rounded-full border border-border bg-surface px-4 py-2 text-xs font-semibold text-forest hover:bg-cream-deep"
              >
                Inspect M1-02 Component Kit
              </Link>
            }
          />
        )}
      </Card>
    </div>
  );
};

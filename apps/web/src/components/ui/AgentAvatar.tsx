import React from 'react';
import {
  Activity,
  BarChart3,
  BookOpen,
  Briefcase,
  Compass,
  Gavel,
  LineChart,
  MessageSquareWarning,
  Scale,
  SearchCheck,
  ShieldCheck,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import { AgentRole } from '@/types/api';

export interface AgentAvatarProps {
  agent: AgentRole;
  size?: 'sm' | 'md' | 'lg';
  showLabel?: boolean;
  active?: boolean;
  className?: string;
}

const AGENT_META: Record<
  AgentRole,
  {
    label: string;
    classes: string;
    Icon: React.ComponentType<{ className?: string; 'aria-hidden'?: boolean }>;
  }
> = {
  boss: {
    label: 'Boss Agent',
    classes: 'bg-forest text-white border-forest',
    Icon: Briefcase,
  },
  research: {
    label: 'Research Agent',
    classes: 'bg-pastel-sky text-pastel-sky-text border-pastel-sky-border',
    Icon: SearchCheck,
  },
  market: {
    label: 'Market Analysis',
    classes: 'bg-pastel-mint text-pastel-mint-text border-pastel-mint-border',
    Icon: BarChart3,
  },
  sentiment: {
    label: 'Social Sentiment',
    classes: 'bg-pastel-sand text-pastel-sand-text border-pastel-sand-border',
    Icon: MessageSquareWarning,
  },
  shield: {
    label: 'Shield',
    classes: 'bg-pastel-rose text-pastel-rose-text border-pastel-rose-border',
    Icon: ShieldCheck,
  },
  bull: {
    label: 'Bullish',
    classes: 'bg-pastel-mint text-pastel-mint-text border-pastel-mint-border',
    Icon: TrendingUp,
  },
  bear: {
    label: 'Bearish',
    classes: 'bg-pastel-rose text-pastel-rose-text border-pastel-rose-border',
    Icon: TrendingDown,
  },
  neutral: {
    label: 'Neutral',
    classes: 'bg-pastel-sand text-pastel-sand-text border-pastel-sand-border',
    Icon: Scale,
  },
  judge: {
    label: 'Debate Judge',
    classes: 'bg-pastel-lavender text-pastel-lavender-text border-pastel-lavender-border',
    Icon: Gavel,
  },
  forecast: {
    label: 'Forecast Engine',
    classes: 'bg-pastel-sky text-pastel-sky-text border-pastel-sky-border',
    Icon: LineChart,
  },
  risk: {
    label: 'Risk Engine',
    classes: 'bg-pastel-lavender text-pastel-lavender-text border-pastel-lavender-border',
    Icon: Activity,
  },
  explainer: {
    label: 'Explainer',
    classes: 'bg-pastel-mint text-pastel-mint-text border-pastel-mint-border',
    Icon: BookOpen,
  },
};

export const AgentAvatar: React.FC<AgentAvatarProps> = ({
  agent,
  size = 'md',
  showLabel = false,
  active = false,
  className = '',
}) => {
  const meta = AGENT_META[agent] ?? {
    label: agent,
    classes: 'bg-pastel-sky text-pastel-sky-text border-pastel-sky-border',
    Icon: Compass,
  };
  const { Icon } = meta;

  const boxSize =
    size === 'sm' ? 'h-7 w-7' : size === 'lg' ? 'h-11 w-11' : 'h-9 w-9';
  const iconSize =
    size === 'sm' ? 'h-3.5 w-3.5' : size === 'lg' ? 'h-5 w-5' : 'h-4 w-4';

  return (
    <div className={`inline-flex items-center gap-2 ${className}`}>
      <span
        className={`relative inline-flex shrink-0 items-center justify-center rounded-full border ${boxSize} ${meta.classes} ${
          active ? 'ring-2 ring-accent ring-offset-2 ring-offset-surface' : ''
        }`}
        aria-label={meta.label}
      >
        <Icon className={iconSize} aria-hidden />
        {active && (
          <span className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full bg-accent ring-2 ring-surface" />
        )}
      </span>
      {showLabel && <span className="text-xs font-medium text-ink">{meta.label}</span>}
    </div>
  );
};

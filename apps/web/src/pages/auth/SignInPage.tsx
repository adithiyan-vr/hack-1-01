import React, { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowRight, Compass, KeyRound, Lock, Mail, Sparkles } from 'lucide-react';
import { APP_NAME, APP_TAGLINE } from '@/lib/constants';
import { useAuth } from '@/lib/auth';
import { Badge, Card, DisclaimerBanner } from '@/components/ui';

export const SignInPage: React.FC = () => {
  const { signIn, signInDemo, isMockAuth } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const fromPath = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname || '/';

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    const result = await signIn(email, password);
    setSubmitting(false);
    if (result.error) {
      setError(result.error);
      return;
    }
    navigate(fromPath, { replace: true });
  };

  const handleDemoLogin = async () => {
    setError(null);
    setSubmitting(true);
    const result = await signInDemo();
    setSubmitting(false);
    if (result.error) {
      setError(result.error);
      return;
    }
    navigate(fromPath, { replace: true });
  };

  return (
    <div className="flex min-h-screen flex-col justify-between bg-cream px-4 py-8">
      <div className="mx-auto w-full max-w-md space-y-6">
        <div className="text-center">
          <div className="mx-auto inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-forest text-white shadow-card">
            <Compass className="h-6 w-6" aria-hidden />
          </div>
          <h1 className="mt-4 font-display text-4xl tracking-tight text-ink">{APP_NAME}</h1>
          <p className="mt-1 text-sm text-muted">{APP_TAGLINE}</p>
        </div>

        <DisclaimerBanner compact />

        <Card padding="lg">
          <div className="mb-5 flex items-center justify-between gap-2">
            <div>
              <h2 className="font-serif text-xl font-medium text-ink">Sign in to Research Desk</h2>
              <p className="text-xs text-muted">
                Access cited reports, calibrated forecasts, and your paper portfolio.
              </p>
            </div>
            <Badge variant={isMockAuth ? 'cached' : 'live'} label={isMockAuth ? 'Mock Auth' : 'Supabase'} />
          </div>

          {error && (
            <div
              role="alert"
              className="mb-4 rounded-xl border border-pastel-rose-border bg-pastel-rose px-3.5 py-2.5 text-xs font-medium text-pastel-rose-text"
            >
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="signin-email" className="mb-1.5 block text-xs font-medium text-ink">
                Email address
              </label>
              <div className="relative">
                <Mail className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
                <input
                  id="signin-email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="aarav@example.com"
                  className="w-full rounded-xl border border-border bg-surface-soft py-2.5 pl-9 pr-3 text-sm text-ink placeholder:text-muted focus:border-forest focus:outline-none focus:ring-2 focus:ring-forest/15"
                />
              </div>
            </div>

            <div>
              <label htmlFor="signin-password" className="mb-1.5 block text-xs font-medium text-ink">
                Password
              </label>
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
                <input
                  id="signin-password"
                  type="password"
                  required
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 6 characters"
                  className="w-full rounded-xl border border-border bg-surface-soft py-2.5 pl-9 pr-3 text-sm text-ink placeholder:text-muted focus:border-forest focus:outline-none focus:ring-2 focus:ring-forest/15"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-forest px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-forest-hover disabled:opacity-60"
            >
              <KeyRound className="h-4 w-4" aria-hidden />
              <span>{submitting ? 'Signing in...' : 'Sign In'}</span>
              <ArrowRight className="h-4 w-4" aria-hidden />
            </button>
          </form>

          {isMockAuth && (
            <div className="mt-4 border-t border-border pt-4">
              <button
                type="button"
                onClick={handleDemoLogin}
                disabled={submitting}
                className="flex w-full items-center justify-center gap-2 rounded-xl border border-pastel-mint-border bg-pastel-mint/70 px-4 py-2.5 text-xs font-semibold text-pastel-mint-text transition hover:bg-pastel-mint"
              >
                <Sparkles className="h-4 w-4" aria-hidden />
                <span>Quick Demo Sign-In (Aarav — Mock Mode)</span>
              </button>
            </div>
          )}

          <p className="mt-5 text-center text-xs text-muted">
            New to {APP_NAME}?{' '}
            <Link to="/auth/signup" className="font-semibold text-forest hover:underline">
              Create a free paper account
            </Link>
          </p>
        </Card>
      </div>

      <footer className="mt-8 text-center text-xs text-muted">
        <Link to="/components" className="underline hover:text-ink">
          View UI Component Library Demo (M1-02)
        </Link>
      </footer>
    </div>
  );
};

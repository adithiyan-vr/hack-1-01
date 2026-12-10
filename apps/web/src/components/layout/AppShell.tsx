import React, { useEffect, useRef, useState } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import {
  Activity,
  BarChart2,
  Briefcase,
  Clock,
  Compass,
  FileSearch,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  Palette,
  Radio,
  Search,
  ShieldCheck,
  X,
} from 'lucide-react';
import { api, setMockModeOverride, shouldUseMocks } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { APP_NAME, APP_TAGLINE, MARKET_HOLIDAY_NOTE } from '@/lib/constants';
import { usePreferences } from '@/lib/preferences';
import { CompanySearchItem, MarketStatusResponse } from '@/types/api';

interface NavItem {
  to: string;
  label: string;
  shortLabel: string;
  Icon: React.ComponentType<{ className?: string; 'aria-hidden'?: boolean }>;
  end?: boolean;
}

const PRIMARY_NAV: NavItem[] = [
  { to: '/', label: 'Dashboard', shortLabel: 'Home', Icon: LayoutDashboard, end: true },
  { to: '/research', label: 'Research Desk', shortLabel: 'Research', Icon: FileSearch },
  { to: '/debate', label: 'Debate Room', shortLabel: 'Debate', Icon: MessageSquareText },
  { to: '/shield', label: 'Shield & Shock Lab', shortLabel: 'Shield', Icon: ShieldCheck },
];

const SECONDARY_NAV: NavItem[] = [
  { to: '/forecasts', label: 'Forecast Centre', shortLabel: 'Forecasts', Icon: BarChart2 },
  { to: '/evidence', label: 'Evidence Explorer', shortLabel: 'Evidence', Icon: FlaskConical },
  { to: '/portfolio', label: 'Paper Portfolio', shortLabel: 'Portfolio', Icon: Briefcase },
  { to: '/risk', label: 'Risk Centre', shortLabel: 'Risk', Icon: Activity },
];

export const AppShell: React.FC = () => {
  const { user, signOut } = useAuth();
  const { language, setLanguage } = usePreferences();
  const navigate = useNavigate();
  const mocksActive = shouldUseMocks();

  const [marketStatus, setMarketStatus] = useState<MarketStatusResponse | null>(null);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<CompanySearchItem[]>([]);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searching, setSearching] = useState(false);
  const [highlightedIdx, setHighlightedIdx] = useState(-1);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [apiReachable, setApiReachable] = useState<boolean | null>(null);

  const searchBoxRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (mocksActive) {
      setApiReachable(null);
      return;
    }
    let active = true;
    api
      .health()
      .then(() => {
        if (active) setApiReachable(true);
      })
      .catch(() => {
        if (active) setApiReachable(false);
      });
    return () => {
      active = false;
    };
  }, [mocksActive]);

  useEffect(() => {
    let active = true;
    api
      .getMarketStatus()
      .then((res) => {
        if (active) setMarketStatus(res);
      })
      .catch(() => {
        if (active) {
          setMarketStatus({
            open: false,
            session: '9:15-15:30 IST',
            next_change: 'Check NSE hours',
            holiday_note: MARKET_HOLIDAY_NOTE,
          });
        }
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const trimmed = query.trim();
    if (!searchOpen && trimmed.length === 0) return;

    const timer = setTimeout(() => {
      setSearching(true);
      api
        .searchCompanies(trimmed)
        .then((items) => {
          setResults(items);
          setHighlightedIdx(items.length > 0 ? 0 : -1);
        })
        .catch(() => setResults([]))
        .finally(() => setSearching(false));
    }, 150);

    return () => clearTimeout(timer);
  }, [query, searchOpen]);

  useEffect(() => {
    const onOutsideClick = (event: MouseEvent) => {
      if (searchBoxRef.current && !searchBoxRef.current.contains(event.target as Node)) {
        setSearchOpen(false);
      }
    };
    document.addEventListener('mousedown', onOutsideClick);
    return () => document.removeEventListener('mousedown', onOutsideClick);
  }, []);

  const handleSelectCompany = (company: CompanySearchItem) => {
    setSearchOpen(false);
    setQuery('');
    navigate(`/research?ticker=${encodeURIComponent(company.ticker)}`);
  };

  const handleSearchKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (!searchOpen) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setHighlightedIdx((prev) => (results.length === 0 ? -1 : (prev + 1) % results.length));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setHighlightedIdx((prev) =>
        results.length === 0 ? -1 : (prev - 1 + results.length) % results.length
      );
    } else if (e.key === 'Enter' && highlightedIdx >= 0 && results[highlightedIdx]) {
      e.preventDefault();
      handleSelectCompany(results[highlightedIdx]);
    } else if (e.key === 'Escape') {
      setSearchOpen(false);
    }
  };

  const handleSignOut = async () => {
    await signOut();
    navigate('/auth/signin', { replace: true });
  };

  const allNav = [...PRIMARY_NAV, ...SECONDARY_NAV];

  return (
    <div className="min-h-screen bg-cream text-ink md:flex">
      {/* Desktop Left Sidebar */}
      <aside className="hidden md:sticky md:top-0 md:flex md:h-screen md:w-[76px] md:shrink-0 md:flex-col md:justify-between md:bg-forest md:text-white lg:w-60">
        <div className="flex flex-col gap-5 p-3 lg:p-4">
          <NavLink to="/" className="flex items-center gap-3 px-1.5 py-1">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent text-white shadow-sm">
              <Compass className="h-5 w-5" aria-hidden />
            </span>
            <div className="hidden min-w-0 lg:block">
              <div className="font-display text-2xl leading-none tracking-tight text-white">
                {APP_NAME}
              </div>
              <div className="mt-0.5 truncate text-[11px] text-pastel-mint/80">{APP_TAGLINE}</div>
            </div>
          </NavLink>

          <nav aria-label="Primary navigation" className="space-y-1">
            {allNav.map(({ to, label, Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                title={label}
                className={({ isActive }) =>
                  `flex items-center justify-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition lg:justify-start ${
                    isActive
                      ? 'bg-surface text-forest shadow-sm'
                      : 'text-white/80 hover:bg-forest-hover hover:text-white'
                  }`
                }
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden />
                <span className="hidden truncate lg:inline">{label}</span>
              </NavLink>
            ))}
          </nav>
        </div>

        <div className="space-y-2 border-t border-white/15 p-3 lg:p-4">
          <NavLink
            to="/components"
            title="UI Component Kit"
            className={({ isActive }) =>
              `flex items-center justify-center gap-3 rounded-xl px-3 py-2 text-xs font-medium transition lg:justify-start ${
                isActive
                  ? 'bg-surface text-forest'
                  : 'text-white/75 hover:bg-forest-hover hover:text-white'
              }`
            }
          >
            <Palette className="h-4 w-4 shrink-0" aria-hidden />
            <span className="hidden lg:inline">UI Kit & SSE Demo</span>
          </NavLink>

          <button
            type="button"
            onClick={handleSignOut}
            title="Sign out"
            className="flex w-full items-center justify-center gap-3 rounded-xl px-3 py-2 text-xs font-medium text-white/80 transition hover:bg-forest-hover hover:text-white lg:justify-start"
          >
            <LogOut className="h-4 w-4 shrink-0" aria-hidden />
            <span className="hidden lg:inline">Sign out ({user?.displayName || 'Investor'})</span>
          </button>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col pb-20 md:pb-0">
        {/* Top Bar */}
        <header className="sticky top-0 z-30 border-b border-border bg-cream/95 px-3 py-3 backdrop-blur-sm sm:px-6">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2.5 sm:flex-nowrap sm:gap-4">
            {/* Mobile Brand Mark */}
            <NavLink to="/" className="flex items-center gap-2 md:hidden">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-forest text-white">
                <Compass className="h-4 w-4" aria-hidden />
              </span>
              <span className="font-display text-xl text-ink">{APP_NAME}</span>
            </NavLink>

            {/* Market Open/Closed Pill */}
            <div className="flex items-center gap-2 md:order-2">
              <div
                title={marketStatus?.holiday_note || MARKET_HOLIDAY_NOTE}
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold tracking-wide ${
                  marketStatus?.open
                    ? 'border-pastel-mint-border bg-pastel-mint text-pastel-mint-text'
                    : 'border-pastel-sand-border bg-pastel-sand text-pastel-sand-text'
                }`}
              >
                {marketStatus?.open ? (
                  <Radio className="h-3.5 w-3.5 animate-pulse" aria-hidden />
                ) : (
                  <Clock className="h-3.5 w-3.5" aria-hidden />
                )}
                <span>{marketStatus?.open ? 'MARKET OPEN' : 'MARKET CLOSED'}</span>
                <span className="hidden text-[10px] font-normal opacity-80 xl:inline">
                  · {marketStatus?.session || '9:15–15:30 IST'}
                </span>
              </div>

              <div className="inline-flex rounded-full border border-border bg-surface p-0.5">
                {(['en', 'hi', 'ml'] as const).map((lang) => (
                  <button
                    key={lang}
                    type="button"
                    onClick={() => setLanguage(lang)}
                    aria-label={`Set language ${lang}`}
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase transition ${
                      language === lang ? 'bg-forest text-white' : 'text-muted hover:text-ink'
                    }`}
                  >
                    {lang}
                  </button>
                ))}
              </div>

              <button
                type="button"
                onClick={() => {
                  setMockModeOverride(!mocksActive);
                  window.location.reload();
                }}
                title="Toggle between Mock Fixtures and Live Backend API"
                className={`inline-flex rounded-full border px-2.5 py-1 text-[11px] font-medium transition ${
                  mocksActive
                    ? 'border-pastel-sand-border bg-pastel-sand text-pastel-sand-text'
                    : apiReachable === false
                      ? 'border-pastel-rose-border bg-pastel-rose text-pastel-rose-text'
                      : 'border-pastel-mint-border bg-pastel-mint text-pastel-mint-text'
                }`}
              >
                {mocksActive
                  ? 'Mocks On'
                  : apiReachable === false
                    ? 'Live API (Offline)'
                    : 'Live API'}
              </button>
            </div>

            {/* Global Search (name, ticker, or alias like A03 / Company A17) */}
            <div ref={searchBoxRef} className="relative w-full min-w-0 sm:max-w-md md:order-1 md:flex-1">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
                aria-hidden
              />
              <input
                type="search"
                value={query}
                onFocus={() => setSearchOpen(true)}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setSearchOpen(true);
                }}
                onKeyDown={handleSearchKeyDown}
                placeholder='Search NIFTY 50, ticker, or alias (e.g. "A03", "HDFC")'
                aria-label="Search companies by name, ticker, or alias"
                className="w-full rounded-full border border-border bg-surface py-2 pl-9 pr-4 text-xs text-ink shadow-sm placeholder:text-muted focus:border-forest focus:outline-none focus:ring-2 focus:ring-forest/15 sm:text-sm"
              />

              {searchOpen && (
                <div
                  role="listbox"
                  aria-label="Company search results"
                  className="absolute left-0 right-0 top-full z-40 mt-2 max-h-72 overflow-y-auto rounded-2xl border border-border-strong bg-surface p-1.5 shadow-elevated"
                >
                  {searching ? (
                    <div className="px-3 py-3 text-xs text-muted">Searching NIFTY 50...</div>
                  ) : results.length === 0 ? (
                    <div className="px-3 py-3 text-xs text-muted">
                      No matching company found for “{query}”.
                    </div>
                  ) : (
                    results.map((item, idx) => (
                      <button
                        key={item.ticker}
                        type="button"
                        role="option"
                        aria-selected={idx === highlightedIdx}
                        onClick={() => handleSelectCompany(item)}
                        className={`flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2 text-left transition ${
                          idx === highlightedIdx ? 'bg-pastel-mint/60' : 'hover:bg-cream'
                        }`}
                      >
                        <div className="min-w-0">
                          <div className="truncate text-xs font-semibold text-ink sm:text-sm">
                            {item.name}
                          </div>
                          <div className="text-[11px] text-muted">
                            {item.ticker} · {item.sector}
                          </div>
                        </div>
                        {item.alias_code && (
                          <span className="shrink-0 rounded-full border border-border bg-surface-soft px-2 py-0.5 font-mono text-[10px] font-medium text-forest">
                            {item.alias_code}
                          </span>
                        )}
                      </button>
                    ))
                  )}
                </div>
              )}
            </div>
          </div>
        </header>

        {/* Page Content */}
        <main className="mx-auto w-full max-w-7xl flex-1 px-3 py-5 sm:px-6 sm:py-6">
          <Outlet />
        </main>
      </div>

      {/* Mobile Bottom Navigation (< md, safe at 360px) */}
      <nav
        aria-label="Mobile navigation"
        className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-5 border-t border-border bg-surface/95 backdrop-blur-sm md:hidden"
      >
        {PRIMARY_NAV.map(({ to, shortLabel, Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={() => setMobileMenuOpen(false)}
            className={({ isActive }) =>
              `flex flex-col items-center justify-center gap-0.5 py-2 text-[10px] font-medium transition ${
                isActive ? 'text-forest' : 'text-muted hover:text-ink'
              }`
            }
          >
            <Icon className="h-4 w-4 shrink-0" aria-hidden />
            <span className="truncate">{shortLabel}</span>
          </NavLink>
        ))}

        <button
          type="button"
          onClick={() => setMobileMenuOpen((prev) => !prev)}
          aria-expanded={mobileMenuOpen}
          className="flex flex-col items-center justify-center gap-0.5 py-2 text-[10px] font-medium text-muted hover:text-ink"
        >
          {mobileMenuOpen ? (
            <X className="h-4 w-4 shrink-0" aria-hidden />
          ) : (
            <Menu className="h-4 w-4 shrink-0" aria-hidden />
          )}
          <span>More</span>
        </button>
      </nav>

      {/* Mobile "More" Drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-x-0 bottom-14 z-30 border-t border-border-strong bg-surface p-4 shadow-elevated md:hidden">
          <div className="grid grid-cols-2 gap-2">
            {SECONDARY_NAV.map(({ to, label, Icon }) => (
              <NavLink
                key={to}
                to={to}
                onClick={() => setMobileMenuOpen(false)}
                className={({ isActive }) =>
                  `flex items-center gap-2 rounded-xl border px-3 py-2.5 text-xs font-medium ${
                    isActive
                      ? 'border-forest bg-forest text-white'
                      : 'border-border bg-surface-soft text-ink'
                  }`
                }
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden />
                <span className="truncate">{label}</span>
              </NavLink>
            ))}
            <NavLink
              to="/components"
              onClick={() => setMobileMenuOpen(false)}
              className="flex items-center gap-2 rounded-xl border border-border bg-surface-soft px-3 py-2.5 text-xs font-medium text-ink"
            >
              <Palette className="h-4 w-4 shrink-0" aria-hidden />
              <span className="truncate">UI Kit Demo</span>
            </NavLink>
            <button
              type="button"
              onClick={handleSignOut}
              className="flex items-center gap-2 rounded-xl border border-pastel-rose-border bg-pastel-rose/50 px-3 py-2.5 text-xs font-medium text-pastel-rose-text"
            >
              <LogOut className="h-4 w-4 shrink-0" aria-hidden />
              <span className="truncate">Sign out</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

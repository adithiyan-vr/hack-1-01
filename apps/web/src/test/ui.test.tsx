import { describe, expect, it, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { AuthProvider } from '@/lib/auth';
import { PreferencesProvider } from '@/lib/preferences';
import { CitationChip, DisclaimerBanner } from '@/components/ui';
import { ComponentsDemoPage } from '@/pages/ComponentsDemoPage';
import { ProtectedRoute } from '@/components/auth/ProtectedRoute';
import { AppShell } from '@/components/layout/AppShell';
import { DashboardPage } from '@/pages/DashboardPage';
import { SignInPage } from '@/pages/auth/SignInPage';
import reportMock from '@/mocks/researchReport.json';
import { Claim, Evidence } from '@/types/api';

describe('M1 UI Components & Auth Guard', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('renders DisclaimerBanner with required educational text', () => {
    render(<DisclaimerBanner />);
    expect(
      screen.getByText(/Education, not investment advice\. Not SEBI-registered advice\. Paper trades only\./i)
    ).toBeInTheDocument();
  });

  it('opens CitationChip popover showing verbatim passage on click', () => {
    const claim = reportMock.claims[1] as Claim;
    const evidence = reportMock.evidence as Evidence[];

    render(<CitationChip claim={claim} evidence={evidence} label="C2" />);
    const btn = screen.getByRole('button', { name: /C2/i });
    fireEvent.click(btn);

    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText(/Consolidated revenue for the quarter increased by 7\.2%/i)).toBeInTheDocument();
  });

  it('renders the storybook-less ComponentsDemoPage with all component sections', () => {
    render(
      <MemoryRouter>
        <ComponentsDemoPage />
      </MemoryRouter>
    );

    expect(screen.getByText('Component Library & SSE Demo')).toBeInTheDocument();
    expect(screen.getByText('1. DisclaimerBanner')).toBeInTheDocument();
    expect(screen.getByText('2. StatTile (with Sparklines)')).toBeInTheDocument();
    expect(screen.getByText('3. Badge (Colour Always Paired With Icon)')).toBeInTheDocument();
    expect(screen.getByText('4. AgentAvatar')).toBeInTheDocument();
    expect(screen.getByText('5. CitationChip (Click Chips to Inspect Evidence Passage)')).toBeInTheDocument();
    expect(screen.getByText('9. SSE Fetch-Reader Hook Demo (M1-06 Mock Stream Replay)')).toBeInTheDocument();
  });

  it('renders DashboardPage data when authenticated in mock mode', async () => {
    localStorage.setItem(
      'signaldesk_mock_session_v1',
      JSON.stringify({
        user: {
          id: 'demo-user-aarav',
          email: 'aarav@signaldesk.local',
          displayName: 'Aarav',
          isMockSession: true,
        },
        accessToken: 'mock-jwt-demo-user-aarav',
      })
    );

    render(
      <AuthProvider>
        <MemoryRouter>
          <ProtectedRoute>
            <DashboardPage />
          </ProtectedRoute>
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Welcome back, Aarav/i)).toBeInTheDocument();
    });

    await waitFor(() => {
      expect(screen.getByText('24,812.45')).toBeInTheDocument();
      expect(screen.getByText('81,542.80')).toBeInTheDocument();
      expect(screen.getByText('NIFTY 50 Movers')).toBeInTheDocument();
      expect(screen.getByText('Recent Market News')).toBeInTheDocument();
      expect(screen.getByText('AI Activity Feed')).toBeInTheDocument();
    });
  });

  it('redirects unauthenticated users to /auth/signin and unlocks protected dashboard on demo login', async () => {
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={['/']}>
          <Routes>
            <Route path="/auth/signin" element={<SignInPage />} />
            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <DashboardPage />
                </ProtectedRoute>
              }
            />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Sign in to Research Desk')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Quick Demo Sign-In/i }));

    await waitFor(() => {
      expect(screen.getByText(/Welcome back, Aarav/i)).toBeInTheDocument();
    });
  });

  it('renders AppShell market pill and searches company by alias A03', async () => {
    localStorage.setItem(
      'signaldesk_mock_session_v1',
      JSON.stringify({
        user: {
          id: 'demo-user-aarav',
          email: 'aarav@signaldesk.local',
          displayName: 'Aarav',
          isMockSession: true,
        },
        accessToken: 'mock-jwt-demo-user-aarav',
      })
    );

    render(
      <AuthProvider>
        <PreferencesProvider>
          <MemoryRouter initialEntries={['/']}>
            <Routes>
              <Route path="/" element={<AppShell />}>
                <Route index element={<div>Home Content</div>} />
                <Route path="research" element={<div>Research Page</div>} />
              </Route>
            </Routes>
          </MemoryRouter>
        </PreferencesProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('MARKET CLOSED')).toBeInTheDocument();
    });

    const searchInput = screen.getByLabelText(/Search companies by name, ticker, or alias/i);
    fireEvent.focus(searchInput);
    fireEvent.change(searchInput, { target: { value: 'A03' } });

    await waitFor(() => {
      expect(screen.getByText('HDFC Bank')).toBeInTheDocument();
      expect(screen.getByText('Company A03')).toBeInTheDocument();
    });
  });
});

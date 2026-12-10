import type { ReactElement } from 'react';
import { beforeEach, describe, expect, it } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { PreferencesProvider } from '@/lib/preferences';
import { ResearchDeskPage } from '@/pages/ResearchDeskPage';
import { EvidenceExplorerPage } from '@/pages/EvidenceExplorerPage';
import { DebateRoomPage } from '@/pages/DebateRoomPage';
import { ForecastCentrePage } from '@/pages/ForecastCentrePage';
import { ShieldShockPage } from '@/pages/ShieldShockPage';
import { PortfolioPage } from '@/pages/PortfolioPage';
import { RiskCentrePage } from '@/pages/RiskCentrePage';

function renderWithProviders(ui: ReactElement) {
  return render(
    <PreferencesProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </PreferencesProvider>
  );
}

describe('Phase 2 M1 Pages', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('renders ResearchDeskPage with statements, charts, CitationChips, and Explainer', async () => {
    renderWithProviders(<ResearchDeskPage />);

    await waitFor(() => {
      expect(screen.getByText(/Reliance Industries \(RELIANCE\.NS\)/i)).toBeInTheDocument();
      expect(screen.getByText('Key Financial Statements')).toBeInTheDocument();
      expect(screen.getByText(/Verified Research Report/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'hi' }));
    fireEvent.click(screen.getByRole('button', { name: /Explain like I'm new/i }));

    await waitFor(() => {
      expect(screen.getByText(/सरल भाषा \(Hindi\):/i)).toBeInTheDocument();
    });
  });

  it('filters claims in EvidenceExplorerPage and shows verbatim evidence passages', async () => {
    renderWithProviders(<EvidenceExplorerPage />);

    await waitFor(() => {
      expect(screen.getByText('Evidence Explorer')).toBeInTheDocument();
      expect(screen.getAllByText(/RIL Quarterly Financial Results/i).length).toBeGreaterThan(0);
    });

    fireEvent.click(screen.getByRole('button', { name: 'unverified' }));

    await waitFor(() => {
      expect(
        screen.getByText(/New energy investments may broaden medium-term EBITDA contribution/i)
      ).toBeInTheDocument();
    });
  });

  it('streams DebateRoomPage rounds and displays Judge verdict + history', async () => {
    renderWithProviders(<DebateRoomPage />);

    await waitFor(() => {
      expect(screen.getByText('Multi-Agent Debate Room')).toBeInTheDocument();
      expect(screen.getByText('Judge Verdict')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Launch 2-Round Debate/i }));

    await waitFor(
      () => {
        expect(screen.getByText(/What Would Change My Mind/i)).toBeInTheDocument();
      },
      { timeout: 6000 }
    );
  });

  it('renders ForecastCentrePage metrics, reliability diagram, and generates live forecast', async () => {
    renderWithProviders(<ForecastCentrePage />);

    await waitFor(() => {
      expect(screen.getByText('AI Forecast Centre')).toBeInTheDocument();
      expect(screen.getByText('Model Brier Score')).toBeInTheDocument();
      expect(screen.getByText('0.214')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Generate Model Forecast/i }));

    await waitFor(() => {
      expect(screen.getByText('TCS.NS')).toBeInTheDocument();
    });
  });

  it('runs ShieldShockPage presets showing blocked panel on Poisoned Document', async () => {
    renderWithProviders(<ShieldShockPage />);

    await waitFor(() => {
      expect(screen.getByText('Shield & Market Shock Lab')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Poisoned Document'));

    await waitFor(
      () => {
        expect(screen.getByText('Quarantined Payload')).toBeInTheDocument();
        expect(screen.getByText(/No stored state modified/i)).toBeInTheDocument();
      },
      { timeout: 6000 }
    );
  });

  it('shows server limit-violation toast in PortfolioPage when buying past stock cap', async () => {
    renderWithProviders(<PortfolioPage />);

    await waitFor(() => {
      expect(screen.getByText('Smart Paper Portfolio')).toBeInTheDocument();
      expect(screen.getByText('Current Paper Holdings')).toBeInTheDocument();
    });

    const select = screen.getByLabelText('NIFTY 50 Stock');
    fireEvent.change(select, { target: { value: 'INFY.NS' } });

    const qtyInput = screen.getByLabelText('Quantity');
    fireEvent.change(qtyInput, { target: { value: '5' } });

    fireEvent.click(screen.getByRole('button', { name: /Submit Paper BUY/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/Limit Violation/i);
    });
  });

  it('runs natural-language stress test and displays 2020 replay in RiskCentrePage', async () => {
    renderWithProviders(<RiskCentrePage />);

    await waitFor(() => {
      expect(screen.getByText('Risk Analysis Centre')).toBeInTheDocument();
      expect(screen.getByText(/Feb–Mar 2020 Historical Replay/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Run Stress Test/i }));

    await waitFor(() => {
      expect(screen.getByText(/Stress Result: NIFTY 50 Market Fall \(-15%\)/i)).toBeInTheDocument();
    });
  });
});

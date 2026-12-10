import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { ProtectedRoute } from '@/components/auth/ProtectedRoute';
import { AppShell } from '@/components/layout/AppShell';
import { AuthProvider } from '@/lib/auth';
import { PreferencesProvider } from '@/lib/preferences';
import { ComponentsDemoPage } from '@/pages/ComponentsDemoPage';
import { DashboardPage } from '@/pages/DashboardPage';
import { DebateRoomPage } from '@/pages/DebateRoomPage';
import { EvidenceExplorerPage } from '@/pages/EvidenceExplorerPage';
import { ForecastCentrePage } from '@/pages/ForecastCentrePage';
import { PortfolioPage } from '@/pages/PortfolioPage';
import { ResearchDeskPage } from '@/pages/ResearchDeskPage';
import { RiskCentrePage } from '@/pages/RiskCentrePage';
import { ShieldShockPage } from '@/pages/ShieldShockPage';
import { SignInPage } from '@/pages/auth/SignInPage';
import { SignUpPage } from '@/pages/auth/SignUpPage';

export const App: React.FC = () => {
  return (
    <AuthProvider>
      <PreferencesProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/auth/signin" element={<SignInPage />} />
            <Route path="/auth/signup" element={<SignUpPage />} />
            <Route path="/components" element={<ComponentsDemoPage />} />

            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <AppShell />
                </ProtectedRoute>
              }
            >
              <Route index element={<DashboardPage />} />
              <Route path="research" element={<ResearchDeskPage />} />
              <Route path="debate" element={<DebateRoomPage />} />
              <Route path="shield" element={<ShieldShockPage />} />
              <Route path="forecasts" element={<ForecastCentrePage />} />
              <Route path="evidence" element={<EvidenceExplorerPage />} />
              <Route path="portfolio" element={<PortfolioPage />} />
              <Route path="risk" element={<RiskCentrePage />} />
            </Route>

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </PreferencesProvider>
    </AuthProvider>
  );
};

export default App;

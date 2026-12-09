import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { ProtectedRoute } from '@/components/auth/ProtectedRoute';
import { AppShell } from '@/components/layout/AppShell';
import { AuthProvider } from '@/lib/auth';
import { ComponentsDemoPage } from '@/pages/ComponentsDemoPage';
import { DashboardPage } from '@/pages/DashboardPage';
import { ModulePreviewPage } from '@/pages/ModulePreviewPage';
import { ResearchPreviewPage } from '@/pages/ResearchPreviewPage';
import { SignInPage } from '@/pages/auth/SignInPage';
import { SignUpPage } from '@/pages/auth/SignUpPage';

export const App: React.FC = () => {
  return (
    <AuthProvider>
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
            <Route path="research" element={<ResearchPreviewPage />} />
            <Route
              path="debate"
              element={
                <ModulePreviewPage
                  title="Multi-Agent Debate Room"
                  subtitle="Bull, Bear, Neutral rounds and Judge verdict streamed over SSE."
                  agent="judge"
                  phaseNote="M1-09 full debate UI connects to M3-07; replay mock debate stream below."
                  mockStreamKind="debate"
                />
              }
            />
            <Route
              path="shield"
              element={
                <ModulePreviewPage
                  title="Shield & Market Shock Lab"
                  subtitle="Manipulation detection, prompt injection quarantine, and shock simulations."
                  agent="shield"
                  phaseNote="M1-11 Shock Lab UI connects to M3-09/M3-10; replay mock shock stream below."
                  mockStreamKind="shock"
                />
              }
            />
            <Route
              path="forecasts"
              element={
                <ModulePreviewPage
                  title="AI Forecast Centre"
                  subtitle="20-trading-day outperformance probabilities, reliability diagram, and Brier score."
                  agent="forecast"
                  phaseNote="M1-10 connects to M2-08 walk-forward backtest & resolver metrics."
                />
              }
            />
            <Route
              path="evidence"
              element={
                <ModulePreviewPage
                  title="Evidence Explorer"
                  subtitle="Inspect exact source passages, verification status, and citation accuracy."
                  agent="research"
                  phaseNote="M1-08 connects to M3-03/M3-05 claim verification records."
                />
              }
            />
            <Route
              path="portfolio"
              element={
                <ModulePreviewPage
                  title="Smart Paper Portfolio"
                  subtitle="₹1,00,000 virtual portfolio with server-side concentration limits."
                  agent="boss"
                  phaseNote="M1-12 connects to M2-10 limits engine (20% stock / 35% sector / 5% cash)."
                />
              }
            />
            <Route
              path="risk"
              element={
                <ModulePreviewPage
                  title="Risk Analysis Centre"
                  subtitle="Drawdown, beta, HHI concentration, Feb–Mar 2020 replay, and deterministic stress tests."
                  agent="risk"
                  phaseNote="M1-13 connects to M2-11 deterministic risk engine."
                />
              }
            />
          </Route>

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
};

export default App;

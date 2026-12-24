import { BrowserRouter, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { useBackendStatus } from './api/health.ts';
import { BackendStatus } from './components/BackendStatus.tsx';
import { CompanyView } from './components/CompanyView.tsx';
import { ErrorBoundary } from './components/ErrorBoundary.tsx';
import { ScreenerView } from './components/ScreenerView.tsx';
import { StockChartView } from './components/StockChartView.tsx';
import { WatchlistsView } from './components/WatchlistsView.tsx';

function AppShell() {
  const status = useBackendStatus();
  const location = useLocation();
  const isTechnicalsActive =
    location.pathname.startsWith('/chart') ||
    location.pathname.startsWith('/technicals') ||
    /^\/stocks\/[^/]+\/[^/]+/.test(location.pathname);
  const isScreenersActive =
    location.pathname.startsWith('/screeners') || location.pathname.startsWith('/watchlists');
  const isStocksActive =
    !isTechnicalsActive &&
    !isScreenersActive &&
    (location.pathname === '/' ||
      location.pathname.startsWith('/stocks') ||
      location.pathname.startsWith('/screener') ||
      location.pathname.startsWith('/companies/'));

  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-stone-200 bg-white">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-4 px-4">
          <div className="flex items-center gap-6">
            <h1 className="text-base font-semibold tracking-tight text-stone-900">
              Stock Screener
            </h1>
            <nav aria-label="Primary" className="flex items-center gap-1">
              <NavLink
                to="/stocks"
                className={() =>
                  `rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                    isStocksActive
                      ? 'bg-stone-900 text-white'
                      : 'text-stone-600 hover:bg-stone-100 hover:text-stone-900'
                  }`
                }
              >
                All Stocks
              </NavLink>
              <NavLink
                to="/screeners"
                className={() =>
                  `rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                    isScreenersActive
                      ? 'bg-stone-900 text-white'
                      : 'text-stone-600 hover:bg-stone-100 hover:text-stone-900'
                  }`
                }
              >
                Screeners
              </NavLink>
              <NavLink
                to="/technicals"
                className={() =>
                  `rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                    isTechnicalsActive
                      ? 'bg-stone-900 text-white'
                      : 'text-stone-600 hover:bg-stone-100 hover:text-stone-900'
                  }`
                }
              >
                Technical Analyser
              </NavLink>
            </nav>
          </div>
          <BackendStatus status={status} />
        </div>
      </header>
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:py-8">
        <ErrorBoundary>
          <Routes>
            <Route path="/" element={<ScreenerView />} />
            <Route path="/stocks" element={<ScreenerView />} />
            <Route path="/screeners" element={<WatchlistsView />} />
            <Route path="/technicals" element={<StockChartView />} />
            <Route path="/chart" element={<StockChartView />} />
            <Route path="/stocks/:exchange/:symbol" element={<StockChartView />} />
            <Route path="/companies/:companyId" element={<CompanyView />} />
            <Route path="/screener" element={<Navigate to="/stocks" replace />} />
            <Route path="/watchlists" element={<Navigate to="/screeners" replace />} />
            <Route path="*" element={<Navigate to="/stocks" replace />} />
          </Routes>
        </ErrorBoundary>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppShell />
    </BrowserRouter>
  );
}

import { useBackendStatus } from './api/health.ts';
import { BackendStatus } from './components/BackendStatus.tsx';
import { StockChartView } from './components/StockChartView.tsx';

export default function App() {
  const status = useBackendStatus();

  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-stone-200 bg-white">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-4">
          <h1 className="text-base font-semibold tracking-tight">Stock Screener</h1>
          <BackendStatus status={status} />
        </div>
      </header>
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:py-8">
        <StockChartView />
      </main>
    </div>
  );
}

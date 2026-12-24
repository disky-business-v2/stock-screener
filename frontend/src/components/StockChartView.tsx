import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ApiError } from '../api/client.ts';
import {
  fetchCorporateActions,
  fetchListingPrices,
  fetchListingTechnicals,
  PRESET_PERIODS,
  PRICE_INTERVALS,
  type ChartPeriod,
  type CorporateActionResponse,
  type Exchange,
  type ListingCorporateActionsResponse,
  type ListingPricesResponse,
  type ListingSearchItem,
  type ListingTechnicalsResponse,
  type PriceBarResponse,
  type PriceInterval,
} from '../api/listings.ts';
import {
  formatDate,
  formatDateTime,
  formatInr,
  formatSignedInr,
  formatSignedPercent,
} from '../utils/format.ts';
import type { PriceField, PriceOverlayConfig } from './PriceChart.tsx';
import { StockSearch } from './StockSearch.tsx';

const LazyPriceChart = lazy(() =>
  import('./PriceChart.tsx').then((mod) => ({ default: mod.PriceChart })),
);
const LazyTechnicalAnalysisPanel = lazy(() =>
  import('./TechnicalAnalysisPanel.tsx').then((mod) => ({
    default: mod.TechnicalAnalysisPanel,
  })),
);

type StockViewTab = 'chart' | 'technicals';

interface SelectedListing {
  exchange: Exchange;
  symbol: string;
}

interface FetchResult {
  key: string;
  prices: ListingPricesResponse | null;
  actions: ListingCorporateActionsResponse | null;
  error: string | null;
}

interface TechnicalsFetchResult {
  key: string;
  data: ListingTechnicalsResponse | null;
  error: string | null;
}

function normalizeExchange(raw: string | null | undefined): Exchange | null {
  const upper = raw?.trim().toUpperCase();
  return upper === 'NSE' || upper === 'BSE' ? upper : null;
}

function parsePeriod(raw: string | null, hasCustomDates: boolean): ChartPeriod {
  if (raw === 'custom' || hasCustomDates) return 'custom';
  if (raw && PRESET_PERIODS.includes(raw as Exclude<ChartPeriod, 'custom'>)) {
    return raw as Exclude<ChartPeriod, 'custom'>;
  }
  return '1Y';
}

function parseInterval(raw: string | null): PriceInterval {
  const lower = raw?.trim().toLowerCase();
  return lower === 'weekly' || lower === 'monthly' ? lower : 'daily';
}

function parseTab(raw: string | null): StockViewTab {
  return raw?.trim().toLowerCase() === 'technicals' ? 'technicals' : 'chart';
}

function computeSeriesSummary(bars: PriceBarResponse[], field: PriceField) {
  const values = bars
    .map((bar) => ({ date: bar.date, value: bar[field] }))
    .filter((pt): pt is { date: string; value: number } => pt.value !== null);

  const first = values[0];
  const last = values[values.length - 1];
  if (!first || !last) {
    return { latestClose: null, latestDate: null, delta: null, pct: null };
  }
  if (values.length < 2) {
    return { latestClose: last.value, latestDate: last.date, delta: null, pct: null };
  }
  const delta = last.value - first.value;
  const pct = first.value !== 0 ? delta / first.value : null;
  return { latestClose: last.value, latestDate: last.date, delta, pct };
}

function formatCorporateAction(action: CorporateActionResponse): string {
  if (action.action_type === 'split') {
    return Number.isInteger(action.value) ? `Split ${action.value}:1` : `Split ${action.value}x`;
  }
  return `Dividend ${formatInr(action.value)}/sh`;
}

/** Stock search + interactive price chart with router URL state and lazy-loaded Recharts. */
export function StockChartView() {
  const params = useParams<{ exchange?: string; symbol?: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();

  const paramExchange = normalizeExchange(params.exchange ?? searchParams.get('exchange'));
  const paramSymbol = (params.symbol ?? searchParams.get('symbol') ?? '').trim().toUpperCase();
  const listing: SelectedListing | null = useMemo(
    () => (paramExchange && paramSymbol ? { exchange: paramExchange, symbol: paramSymbol } : null),
    [paramExchange, paramSymbol],
  );

  const appliedStart = searchParams.get('start')?.trim() ?? '';
  const appliedEnd = searchParams.get('end')?.trim() ?? '';
  const period = parsePeriod(searchParams.get('period'), Boolean(appliedStart || appliedEnd));
  const interval = parseInterval(searchParams.get('interval'));
  const activeTab = parseTab(searchParams.get('tab'));

  const [showCustomInputs, setShowCustomInputs] = useState(period === 'custom');
  const [draftStart, setDraftStart] = useState(appliedStart);
  const [draftEnd, setDraftEnd] = useState(appliedEnd);
  const [customError, setCustomError] = useState<string | null>(null);

  const [priceField, setPriceField] = useState<PriceField>('adj_close');
  const [overlays, setOverlays] = useState<PriceOverlayConfig>({
    sma50: false,
    sma200: false,
    bollinger: false,
    oscillator: 'none',
  });
  const [fetchResult, setFetchResult] = useState<FetchResult | null>(null);
  const [technicalsResult, setTechnicalsResult] = useState<TechnicalsFetchResult | null>(null);

  const canFetch = Boolean(listing && (period !== 'custom' || appliedStart || appliedEnd));
  const requestKey =
    listing && canFetch
      ? `${listing.exchange}:${listing.symbol}:${period}:${interval}:${appliedStart}:${appliedEnd}`
      : null;

  useEffect(() => {
    if (!listing || !requestKey) return;

    const controller = new AbortController();
    fetchListingPrices(listing.exchange, listing.symbol, {
      period,
      interval,
      start: period === 'custom' && appliedStart ? appliedStart : undefined,
      end: period === 'custom' && appliedEnd ? appliedEnd : undefined,
      signal: controller.signal,
    })
      .then(async (priceData) => {
        const actionData = await fetchCorporateActions(
          listing.exchange,
          listing.symbol,
          controller.signal,
        ).catch((err: unknown) => {
          if (err instanceof DOMException && err.name === 'AbortError') throw err;
          return null;
        });
        setFetchResult({
          key: requestKey,
          prices: priceData,
          actions: actionData,
          error: null,
        });
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        let message = 'Failed to load price history. Check that the backend is running.';
        if (err instanceof ApiError && err.status === 404) {
          message = `Listing ${listing.exchange}:${listing.symbol} was not found.`;
        } else if (err instanceof ApiError && err.status === 422) {
          message = 'Invalid date range or chart query parameters.';
        }
        setFetchResult({
          key: requestKey,
          prices: null,
          actions: null,
          error: message,
        });
      });

    return () => controller.abort();
  }, [listing, period, interval, appliedStart, appliedEnd, requestKey]);

  const loading = Boolean(requestKey && fetchResult?.key !== requestKey);
  const prices = requestKey && fetchResult?.key === requestKey ? fetchResult.prices : null;
  const actions = requestKey && fetchResult?.key === requestKey ? fetchResult.actions : null;
  const error = requestKey && fetchResult?.key === requestKey ? fetchResult.error : null;

  const bars = prices?.bars ?? [];
  const hasAdjClose = bars.some((b) => b.adj_close !== null);
  const activeField: PriceField =
    priceField === 'adj_close' && prices !== null && !hasAdjClose ? 'close' : priceField;
  const needsTechnicals =
    activeTab === 'technicals' ||
    overlays.sma50 ||
    overlays.sma200 ||
    overlays.bollinger ||
    overlays.oscillator !== 'none';
  const techRequestKey =
    listing && canFetch && needsTechnicals
      ? `${listing.exchange}:${listing.symbol}:${period}:${interval}:${activeField}:${appliedStart}:${appliedEnd}`
      : null;

  useEffect(() => {
    if (!listing || !techRequestKey) return;

    const controller = new AbortController();
    fetchListingTechnicals(listing.exchange, listing.symbol, {
      period,
      interval,
      priceBasis: activeField,
      start: period === 'custom' && appliedStart ? appliedStart : undefined,
      end: period === 'custom' && appliedEnd ? appliedEnd : undefined,
      signal: controller.signal,
    })
      .then((data) => {
        setTechnicalsResult({ key: techRequestKey, data, error: null });
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        let message = 'Failed to load technical indicators.';
        if (err instanceof ApiError && err.status === 404) {
          message = `Listing ${listing.exchange}:${listing.symbol} was not found.`;
        } else if (err instanceof ApiError && err.status === 422) {
          message = 'Invalid date range or technical analysis parameters.';
        }
        setTechnicalsResult({ key: techRequestKey, data: null, error: message });
      });

    return () => controller.abort();
  }, [listing, period, interval, activeField, appliedStart, appliedEnd, techRequestKey]);

  const techLoading = Boolean(techRequestKey && technicalsResult?.key !== techRequestKey);
  const technicals =
    techRequestKey && technicalsResult?.key === techRequestKey ? technicalsResult.data : null;
  const techError =
    techRequestKey && technicalsResult?.key === techRequestKey ? technicalsResult.error : null;

  function buildQueryString(next: {
    period?: ChartPeriod;
    interval?: PriceInterval;
    start?: string;
    end?: string;
    tab?: StockViewTab;
  }) {
    const nextParams = new URLSearchParams();
    const nextPeriod = next.period ?? period;
    const nextInterval = next.interval ?? interval;
    const nextTab = next.tab ?? activeTab;
    nextParams.set('period', nextPeriod);
    nextParams.set('interval', nextInterval);
    if (nextTab === 'technicals') {
      nextParams.set('tab', 'technicals');
    }
    if (nextPeriod === 'custom') {
      const s = next.start ?? appliedStart;
      const e = next.end ?? appliedEnd;
      if (s) nextParams.set('start', s);
      if (e) nextParams.set('end', e);
    }
    return nextParams;
  }

  function handleSelectTab(nextTab: StockViewTab) {
    setSearchParams(buildQueryString({ tab: nextTab }), { replace: true });
  }

  function handleSelectListing(item: ListingSearchItem) {
    setShowCustomInputs(false);
    setDraftStart('');
    setDraftEnd('');
    setCustomError(null);
    const qs = buildQueryString({});
    void navigate(`/stocks/${item.exchange}/${encodeURIComponent(item.symbol)}?${qs.toString()}`);
  }

  function handleSelectPreset(nextPeriod: Exclude<ChartPeriod, 'custom'>) {
    setShowCustomInputs(false);
    setCustomError(null);
    setSearchParams(buildQueryString({ period: nextPeriod }), { replace: true });
  }

  function handleSelectInterval(nextInterval: PriceInterval) {
    setSearchParams(buildQueryString({ interval: nextInterval }), { replace: true });
  }

  function handleToggleCustom() {
    setShowCustomInputs((prev) => !prev);
    setCustomError(null);
    if (!draftStart && prices?.range.effective_start) {
      setDraftStart(prices.range.effective_start);
    }
    if (!draftEnd && prices?.range.effective_end) {
      setDraftEnd(prices.range.effective_end);
    }
  }

  function handleApplyCustom(event: React.FormEvent) {
    event.preventDefault();
    if (!draftStart && !draftEnd) {
      setCustomError('Enter at least a start or end date.');
      return;
    }
    if (draftStart && draftEnd && draftStart > draftEnd) {
      setCustomError('Start date must be on or before end date.');
      return;
    }
    setCustomError(null);
    setSearchParams(buildQueryString({ period: 'custom', start: draftStart, end: draftEnd }), {
      replace: true,
    });
  }

  const summary = computeSeriesSummary(bars, activeField);
  const positive = summary.delta === null || summary.delta >= 0;

  const unavailableOverlays = useMemo(() => {
    if (!technicals || techLoading || techError) return [];
    const missing: string[] = [];
    const techBars = technicals.bars;
    if (overlays.sma50 && !techBars.some((b) => b.sma_50 !== null)) {
      missing.push('50 MA (needs 50+ bars)');
    }
    if (overlays.sma200 && !techBars.some((b) => b.sma_200 !== null)) {
      missing.push('200 MA (needs 200+ bars)');
    }
    if (
      overlays.bollinger &&
      !techBars.some((b) => b.bb_upper !== null && b.bb_lower !== null)
    ) {
      missing.push('Bollinger (needs 20+ bars)');
    }
    if (overlays.oscillator === 'rsi' && !techBars.some((b) => b.rsi_14 !== null)) {
      missing.push('RSI (needs 15+ bars)');
    }
    if (
      overlays.oscillator === 'macd' &&
      !techBars.some((b) => b.macd !== null || b.macd_signal !== null || b.macd_hist !== null)
    ) {
      missing.push('MACD (needs 26+ bars)');
    }
    return missing;
  }, [overlays, techError, techLoading, technicals]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <StockSearch onSelect={handleSelectListing} />
        {prices && (
          <p className="text-xs text-stone-500">
            {prices.range.effective_start && prices.range.effective_end
              ? `${formatDate(prices.range.effective_start)} – ${formatDate(prices.range.effective_end)}`
              : 'No stored price range'}
          </p>
        )}
      </div>

      {!listing && (
        <section className="rounded-xl border border-stone-200 bg-white px-6 py-12 text-center">
          <h2 className="text-base font-medium text-stone-900">Technical Analyser</h2>
          <p className="mt-1.5 text-sm text-stone-500">
            Search for an NSE or BSE stock above to view its price chart, technical indicators, and
            corporate actions.
          </p>
        </section>
      )}

      {listing && (
        <section className="rounded-xl border border-stone-200 bg-white p-5 sm:p-6">
          <div className="flex flex-col gap-4 border-b border-stone-100 pb-5 sm:flex-row sm:items-end sm:justify-between">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-lg font-semibold tracking-tight text-stone-900">
                  {prices?.listing.company_name ?? listing.symbol}
                </h2>
                <span className="rounded bg-stone-100 px-2 py-0.5 text-xs font-medium text-stone-700">
                  {listing.exchange}:{listing.symbol}
                </span>
                {prices && (
                  <Link
                    to={`/companies/${prices.listing.company_id}`}
                    className="rounded border border-stone-200 px-2 py-0.5 text-xs font-medium text-stone-600 hover:bg-stone-50 hover:text-stone-900"
                  >
                    Fundamentals →
                  </Link>
                )}
                {prices && !prices.listing.is_active && (
                  <span className="rounded bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800">
                    Inactive
                  </span>
                )}
              </div>
              {prices && (
                <div className="mt-2 flex flex-wrap items-baseline gap-x-3 gap-y-1 tabular-nums">
                  <span className="text-2xl font-semibold text-stone-900">
                    {formatInr(summary.latestClose)}
                  </span>
                  {summary.delta !== null && (
                    <span
                      className={`text-sm font-medium ${
                        positive ? 'text-emerald-700' : 'text-rose-700'
                      }`}
                    >
                      {formatSignedInr(summary.delta)} ({formatSignedPercent(summary.pct)})
                    </span>
                  )}
                  {summary.latestDate && (
                    <span className="text-xs text-stone-400">
                      as of {formatDate(summary.latestDate)}
                    </span>
                  )}
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div
                role="group"
                aria-label="Chart interval"
                className="inline-flex rounded-lg border border-stone-200 bg-stone-50 p-0.5"
              >
                {PRICE_INTERVALS.map((opt) => {
                  const selected = interval === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => handleSelectInterval(opt.value)}
                      className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                        selected
                          ? 'bg-white text-stone-900 shadow-xs'
                          : 'text-stone-600 hover:text-stone-900'
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          <div className="mt-4 flex gap-2 border-b border-stone-100 pb-4">
            <button
              type="button"
              aria-pressed={activeTab === 'chart'}
              onClick={() => handleSelectTab('chart')}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                activeTab === 'chart'
                  ? 'bg-stone-900 text-white'
                  : 'bg-stone-100 text-stone-600 hover:bg-stone-200 hover:text-stone-900'
              }`}
            >
              Price Chart
            </button>
            <button
              type="button"
              aria-pressed={activeTab === 'technicals'}
              onClick={() => handleSelectTab('technicals')}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                activeTab === 'technicals'
                  ? 'bg-stone-900 text-white'
                  : 'bg-stone-100 text-stone-600 hover:bg-stone-200 hover:text-stone-900'
              }`}
            >
              Technicals
            </button>
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
            <div role="group" aria-label="Chart period" className="flex flex-wrap gap-1">
              {PRESET_PERIODS.map((preset) => {
                const selected = period === preset && !showCustomInputs;
                return (
                  <button
                    key={preset}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => handleSelectPreset(preset)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                      selected
                        ? 'bg-stone-900 text-white'
                        : 'bg-stone-100 text-stone-600 hover:bg-stone-200 hover:text-stone-900'
                    }`}
                  >
                    {preset}
                  </button>
                );
              })}
              <button
                type="button"
                aria-expanded={showCustomInputs}
                aria-pressed={period === 'custom'}
                onClick={handleToggleCustom}
                className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                  period === 'custom' || showCustomInputs
                    ? 'bg-stone-900 text-white'
                    : 'bg-stone-100 text-stone-600 hover:bg-stone-200 hover:text-stone-900'
                }`}
              >
                Custom
              </button>
            </div>

            {prices?.range.truncated && prices.range.effective_start && (
              <p className="text-xs text-amber-700">
                History starts {formatDate(prices.range.effective_start)} (shorter than requested{' '}
                {prices.range.period}).
                {listing.exchange === 'BSE' &&
                  ' Yahoo Finance BSE history can be limited — try the NSE listing for full history.'}
              </p>
            )}
            {!prices?.range.truncated &&
              listing.exchange === 'BSE' &&
              prices &&
              prices.coverage.bar_count > 0 &&
              prices.coverage.bar_count < 250 && (
                <p className="text-xs text-amber-700">
                  Only {prices.coverage.bar_count.toLocaleString('en-IN')} stored daily bars for BSE:
                  {listing.symbol}; Yahoo Finance BSE history can be limited.
                </p>
              )}
          </div>

          {showCustomInputs && (
            <form
              onSubmit={handleApplyCustom}
              className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border border-stone-200 bg-stone-50 p-3"
            >
              <label className="flex flex-col gap-1 text-xs text-stone-600">
                From
                <input
                  type="date"
                  value={draftStart}
                  onChange={(e) => setDraftStart(e.target.value)}
                  className="rounded border border-stone-300 bg-white px-2.5 py-1 text-xs text-stone-900"
                />
              </label>
              <label className="flex flex-col gap-1 text-xs text-stone-600">
                To
                <input
                  type="date"
                  value={draftEnd}
                  onChange={(e) => setDraftEnd(e.target.value)}
                  className="rounded border border-stone-300 bg-white px-2.5 py-1 text-xs text-stone-900"
                />
              </label>
              <button
                type="submit"
                className="rounded-md bg-stone-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-stone-800"
              >
                Apply
              </button>
              {customError && <p className="text-xs text-rose-600">{customError}</p>}
            </form>
          )}

          <div className="mt-5">
            {activeTab === 'chart' && (
              <>
                {loading && (
                  <div className="flex h-80 items-center justify-center rounded-lg border border-stone-100 bg-stone-50/50 text-sm text-stone-500">
                    Loading price history…
                  </div>
                )}
                {!loading && error && (
                  <div
                    role="alert"
                    className="flex h-48 items-center justify-center rounded-lg border border-rose-200 bg-rose-50/60 px-4 text-sm text-rose-700"
                  >
                    {error}
                  </div>
                )}
                {!loading && !error && prices && (
                  <>
                    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-xs text-stone-500">Overlays:</span>
                        <button
                          type="button"
                          aria-pressed={overlays.sma50}
                          onClick={() => setOverlays((prev) => ({ ...prev, sma50: !prev.sma50 }))}
                          className={`rounded-md px-2 py-0.5 text-xs font-medium transition-colors ${
                            overlays.sma50
                              ? 'bg-amber-100 text-amber-900'
                              : 'bg-stone-100 text-stone-600 hover:bg-stone-200'
                          }`}
                        >
                          50 MA
                        </button>
                        <button
                          type="button"
                          aria-pressed={overlays.sma200}
                          onClick={() => setOverlays((prev) => ({ ...prev, sma200: !prev.sma200 }))}
                          className={`rounded-md px-2 py-0.5 text-xs font-medium transition-colors ${
                            overlays.sma200
                              ? 'bg-indigo-100 text-indigo-900'
                              : 'bg-stone-100 text-stone-600 hover:bg-stone-200'
                          }`}
                        >
                          200 MA
                        </button>
                        <button
                          type="button"
                          aria-pressed={overlays.bollinger}
                          onClick={() =>
                            setOverlays((prev) => ({ ...prev, bollinger: !prev.bollinger }))
                          }
                          className={`rounded-md px-2 py-0.5 text-xs font-medium transition-colors ${
                            overlays.bollinger
                              ? 'bg-stone-900 text-white'
                              : 'bg-stone-100 text-stone-600 hover:bg-stone-200'
                          }`}
                        >
                          Bollinger
                        </button>
                      </div>

                      <div className="flex items-center gap-1.5">
                        <span className="text-xs text-stone-500">Oscillator:</span>
                        {(['none', 'rsi', 'macd'] as const).map((osc) => (
                          <button
                            key={osc}
                            type="button"
                            aria-pressed={overlays.oscillator === osc}
                            onClick={() => setOverlays((prev) => ({ ...prev, oscillator: osc }))}
                            className={`rounded-md px-2 py-0.5 text-xs font-medium uppercase transition-colors ${
                              overlays.oscillator === osc
                                ? 'bg-stone-900 text-white'
                                : 'bg-stone-100 text-stone-600 hover:bg-stone-200'
                            }`}
                          >
                            {osc === 'none' ? 'Off' : osc}
                          </button>
                        ))}
                      </div>
                    </div>

                    {needsTechnicals && techLoading && (
                      <p role="status" className="mb-2 text-xs text-stone-500">
                        Loading technical overlays…
                      </p>
                    )}
                    {needsTechnicals && !techLoading && techError && (
                      <p role="alert" className="mb-2 text-xs text-rose-700">
                        {techError}
                      </p>
                    )}
                    {unavailableOverlays.length > 0 && (
                      <p role="status" className="mb-2 text-xs text-amber-700">
                        Not enough price history to plot: {unavailableOverlays.join(', ')} (
                        {prices.coverage.bar_count.toLocaleString('en-IN')} stored daily bars).
                      </p>
                    )}

                    <Suspense
                      fallback={
                        <div className="flex h-80 items-center justify-center rounded-lg border border-stone-100 bg-stone-50/50 text-sm text-stone-500">
                          Loading chart…
                        </div>
                      }
                    >
                      <LazyPriceChart
                        bars={bars}
                        priceField={activeField}
                        positive={positive}
                        technicalBars={technicals?.bars}
                        overlays={overlays}
                      />
                    </Suspense>
                  </>
                )}
              </>
            )}

            {activeTab === 'technicals' && (
              <>
                {(techLoading || loading) && !error && !techError && (
                  <div className="flex h-80 items-center justify-center rounded-lg border border-stone-100 bg-stone-50/50 text-sm text-stone-500">
                    Computing technical indicators…
                  </div>
                )}
                {!loading && !techLoading && (techError || error) && (
                  <div
                    role="alert"
                    className="flex h-48 items-center justify-center rounded-lg border border-rose-200 bg-rose-50/60 px-4 text-sm text-rose-700"
                  >
                    {techError ?? error}
                  </div>
                )}
                {!loading && !techLoading && !error && !techError && technicals && (
                  <Suspense
                    fallback={
                      <div className="flex h-80 items-center justify-center rounded-lg border border-stone-100 bg-stone-50/50 text-sm text-stone-500">
                        Loading technical analyser…
                      </div>
                    }
                  >
                    <LazyTechnicalAnalysisPanel data={technicals} />
                  </Suspense>
                )}
              </>
            )}
          </div>

          {prices && (
            <details className="mt-5 border-t border-stone-100 pt-4 text-xs text-stone-600">
              <summary className="cursor-pointer select-none font-medium text-stone-700 hover:text-stone-900">
                Price basis, data coverage & corporate actions
              </summary>

              <div className="mt-4 grid gap-6 sm:grid-cols-2">
                <div className="space-y-3">
                  <div>
                    <p className="mb-1.5 font-medium text-stone-800">Price Series</p>
                    <div className="inline-flex rounded-lg border border-stone-200 bg-stone-50 p-0.5">
                      <button
                        type="button"
                        aria-pressed={activeField === 'adj_close'}
                        disabled={!hasAdjClose}
                        onClick={() => setPriceField('adj_close')}
                        className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                          activeField === 'adj_close'
                            ? 'bg-white text-stone-900 shadow-xs'
                            : 'text-stone-600 hover:text-stone-900 disabled:opacity-40'
                        }`}
                      >
                        Adjusted Close
                      </button>
                      <button
                        type="button"
                        aria-pressed={activeField === 'close'}
                        onClick={() => setPriceField('close')}
                        className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                          activeField === 'close'
                            ? 'bg-white text-stone-900 shadow-xs'
                            : 'text-stone-600 hover:text-stone-900'
                        }`}
                      >
                        Raw Close
                      </button>
                    </div>
                  </div>

                  <dl className="grid grid-cols-2 gap-y-1.5">
                    <dt className="text-stone-500">Stored coverage</dt>
                    <dd className="text-stone-800">
                      {prices.coverage.first_date && prices.coverage.last_date
                        ? `${formatDate(prices.coverage.first_date)} – ${formatDate(prices.coverage.last_date)}`
                        : '—'}
                    </dd>
                    <dt className="text-stone-500">Daily bars stored</dt>
                    <dd className="tabular-nums text-stone-800">
                      {prices.coverage.bar_count.toLocaleString('en-IN')}
                    </dd>
                    <dt className="text-stone-500">Adjusted through</dt>
                    <dd className="text-stone-800">
                      {formatDate(prices.coverage.adjusted_through)}
                    </dd>
                    <dt className="text-stone-500">Last fetched</dt>
                    <dd className="text-stone-800">
                      {formatDateTime(prices.coverage.last_fetched_at)}
                    </dd>
                  </dl>
                </div>

                <div>
                  <p className="mb-2 font-medium text-stone-800">Corporate Actions</p>
                  {!actions || actions.actions.length === 0 ? (
                    <p className="text-stone-500">No splits or dividends recorded.</p>
                  ) : (
                    <ul className="max-h-40 space-y-1.5 overflow-y-auto pr-1">
                      {actions.actions.map((act) => (
                        <li
                          key={`${act.ex_date}-${act.action_type}`}
                          className="flex items-center justify-between rounded bg-stone-50 px-2.5 py-1.5"
                        >
                          <span className="text-stone-600">{formatDate(act.ex_date)}</span>
                          <span className="font-medium text-stone-900">
                            {formatCorporateAction(act)}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </details>
          )}
        </section>
      )}
    </div>
  );
}

import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiError } from '../api/client.ts';
import type { Exchange } from '../api/listings.ts';
import {
  DEFAULT_SCREENER_COLUMNS,
  enrichScreenerSymbols,
  fetchScreenerMetrics,
  fetchScreenerSectors,
  queryScreener,
  type FilterOperator,
  type PeriodType,
  type ScreenerFilter,
  type ScreenerMetricCatalogItem,
  type ScreenerQueryResponse,
  type ScreenerRow,
} from '../api/screener.ts';
import {
  addWatchlistItem,
  createWatchlist,
  fetchWatchlists,
  type WatchlistSummary,
} from '../api/watchlists.ts';
import {
  formatDate,
  formatInr,
  formatMetricValue,
  formatMissingReason,
  type MetricFormat,
} from '../utils/format.ts';

const PAGE_SIZE = 25;

const FALLBACK_LABELS: Record<string, { label: string; format: MetricFormat }> = {
  market_cap: { label: 'Market Cap', format: 'currency_inr' },
  pe_ratio: { label: 'P/E', format: 'ratio' },
  pb_ratio: { label: 'P/B', format: 'ratio' },
  roe: { label: 'ROE', format: 'percent' },
  roce: { label: 'ROCE', format: 'percent' },
  revenue_growth_yoy: { label: 'Revenue Growth (YoY)', format: 'percent' },
  debt_to_equity: { label: 'Debt / Equity', format: 'ratio' },
};

const OPERATORS: { value: FilterOperator; label: string }[] = [
  { value: 'gt', label: '>' },
  { value: 'gte', label: '>=' },
  { value: 'lt', label: '<' },
  { value: 'lte', label: '<=' },
  { value: 'eq', label: '=' },
  { value: 'between', label: 'between' },
];

interface QueryFetchState {
  key: string;
  data: ScreenerQueryResponse | null;
  error: string | null;
}

/** Default landing screen: multi-filter NSE/BSE stock screener with sorting and pagination. */
export function ScreenerView() {
  const [catalog, setCatalog] = useState<ScreenerMetricCatalogItem[]>([]);
  const [sectors, setSectors] = useState<string[]>([]);

  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [sector, setSector] = useState('');
  const [exchange, setExchange] = useState<Exchange | ''>('');

  const [filters, setFilters] = useState<ScreenerFilter[]>([]);
  const [columns, setColumns] = useState<string[]>([...DEFAULT_SCREENER_COLUMNS]);
  const [sortBy, setSortBy] = useState<string>('market_cap');
  const [sortPeriodType, setSortPeriodType] = useState<PeriodType>('ttm');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [offset, setOffset] = useState(0);

  const [showFilters, setShowFilters] = useState(false);
  const [showColumns, setShowColumns] = useState(false);

  // Filter builder draft state
  const [draftMetric, setDraftMetric] = useState<string>('pe_ratio');
  const [draftOp, setDraftOp] = useState<FilterOperator>('lte');
  const [draftValue, setDraftValue] = useState<string>('');
  const [draftValueTo, setDraftValueTo] = useState<string>('');
  const [draftPeriod, setDraftPeriod] = useState<PeriodType>('ttm');
  const [filterError, setFilterError] = useState<string | null>(null);

  // Screener quick-add popover state
  const [watchlistPickerRow, setWatchlistPickerRow] = useState<ScreenerRow | null>(null);
  const [watchlists, setWatchlists] = useState<WatchlistSummary[] | null>(null);
  const [watchlistNotice, setWatchlistNotice] = useState<string | null>(null);
  const [newScreenerName, setNewScreenerName] = useState('');
  const [pageJumpInput, setPageJumpInput] = useState('');
  const [reloadTick, setReloadTick] = useState(0);
  const [enrichingCount, setEnrichingCount] = useState(0);
  const attemptedEnrichRef = useRef<Set<string>>(new Set());

  const [fetchState, setFetchState] = useState<QueryFetchState | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchScreenerMetrics(controller.signal)
      .then((res) => setCatalog(res.items))
      .catch(() => {});
    fetchScreenerSectors(controller.signal)
      .then((res) => {
        if (Array.isArray(res.items)) setSectors(res.items);
      })
      .catch(() => {});
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setOffset(0);
    }, 200);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const catalogMap = useMemo(() => {
    const map = new Map<string, ScreenerMetricCatalogItem>();
    for (const item of catalog) map.set(item.key, item);
    return map;
  }, [catalog]);

  const requestPayload = useMemo(
    () => ({
      filters,
      sector: sector || null,
      exchange: exchange || null,
      query: debouncedSearch || null,
      columns,
      sort_by: sortBy,
      sort_period_type: sortPeriodType,
      sort_dir: sortDir,
      limit: PAGE_SIZE,
      offset,
    }),
    [
      filters,
      sector,
      exchange,
      debouncedSearch,
      columns,
      sortBy,
      sortPeriodType,
      sortDir,
      offset,
    ],
  );

  const requestKey = `${JSON.stringify(requestPayload)}#${reloadTick}`;

  useEffect(() => {
    const controller = new AbortController();
    queryScreener(requestPayload, controller.signal)
      .then((data) => {
        setFetchState({ key: requestKey, data, error: null });
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        const message =
          err instanceof ApiError
            ? err.message
            : 'Failed to load screener results. Check that the backend is running.';
        setFetchState({ key: requestKey, data: null, error: message });
      });
    return () => controller.abort();
  }, [requestKey, requestPayload]);

  const loading = fetchState?.key !== requestKey;
  const response = fetchState?.key === requestKey ? fetchState.data : null;
  const error = fetchState?.key === requestKey ? fetchState.error : null;

  // Dynamically refresh visible NSE rows that are stale (not from latest trading day) or uncomputed.
  useEffect(() => {
    if (!response || response.rows.length === 0) return;
    const tradingDay = response.latest_trading_day;
    const staleSymbols: string[] = [];
    for (const row of response.rows) {
      if (row.exchange !== 'NSE' || !row.symbol) continue;
      if (attemptedEnrichRef.current.has(row.symbol)) continue;
      const isStaleDate = tradingDay ? !row.latest_price_date || row.latest_price_date < tradingDay : false;
      const hasUncomputedMetric = Object.values(row.metrics).some(
        (cell) => cell.missing_reason === 'not_computed',
      );
      const missingCore =
        row.latest_close === null ||
        row.metrics.market_cap?.value === null ||
        row.metrics.pe_ratio?.value === null ||
        row.metrics.pb_ratio?.value === null ||
        row.metrics.roe?.value === null ||
        row.metrics.roce?.value === null;
      if (isStaleDate || hasUncomputedMetric || missingCore) {
        attemptedEnrichRef.current.add(row.symbol);
        staleSymbols.push(row.symbol);
      }
    }
    if (staleSymbols.length === 0) return;

    const controller = new AbortController();
    let active = true;
    const batch = staleSymbols.slice(0, 25);

    Promise.resolve()
      .then(() => {
        if (active) setEnrichingCount(batch.length);
        return enrichScreenerSymbols(batch, controller.signal);
      })
      .then((res) => {
        if (!active) return;
        if (res.succeeded > 0) {
          setReloadTick((t) => t + 1);
          fetchScreenerSectors(controller.signal)
            .then((s) => {
              if (active && Array.isArray(s.items)) setSectors(s.items);
            })
            .catch(() => {});
        }
      })
      .catch(() => {
        // Non-blocking: table continues showing available cached data.
      })
      .finally(() => {
        if (active) setEnrichingCount(0);
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [response]);

  function metricMeta(key: string): { label: string; format: MetricFormat; period?: PeriodType } {
    const cat = catalogMap.get(key);
    if (cat) {
      return { label: cat.label, format: cat.format, period: cat.period_types[0] };
    }
    return FALLBACK_LABELS[key] ?? { label: key, format: 'number' };
  }

  function handleSort(columnKey: string) {
    setOffset(0);
    if (sortBy === columnKey) {
      setSortDir((prev) => (prev === 'desc' ? 'asc' : 'desc'));
      return;
    }
    setSortBy(columnKey);
    if (columnKey === 'name') {
      setSortDir('asc');
    } else {
      const cat = catalogMap.get(columnKey);
      const preferred = cat?.period_types.includes('ttm') ? 'ttm' : (cat?.period_types[0] ?? 'ttm');
      setSortPeriodType(preferred);
      setSortDir('desc');
    }
  }

  function handleDraftMetricChange(nextMetric: string) {
    setDraftMetric(nextMetric);
    const cat = catalogMap.get(nextMetric);
    if (cat && !cat.period_types.includes(draftPeriod)) {
      setDraftPeriod(cat.period_types[0] ?? 'ttm');
    }
  }

  function handleAddFilter(event: React.FormEvent) {
    event.preventDefault();
    const num = Number(draftValue);
    if (draftValue.trim() === '' || !Number.isFinite(num)) {
      setFilterError('Enter a numeric filter value.');
      return;
    }
    let numTo: number | null = null;
    if (draftOp === 'between') {
      numTo = Number(draftValueTo);
      if (draftValueTo.trim() === '' || !Number.isFinite(numTo)) {
        setFilterError('Enter an upper bound value.');
        return;
      }
      if (num > numTo) {
        setFilterError('Lower bound must be <= upper bound.');
        return;
      }
    }
    setFilterError(null);
    setFilters((prev) => [
      ...prev,
      {
        metric: draftMetric,
        op: draftOp,
        value: num,
        value_to: draftOp === 'between' ? numTo : null,
        period_type: draftPeriod,
      },
    ]);
    setDraftValue('');
    setDraftValueTo('');
    setOffset(0);
  }

  function toggleColumn(key: string) {
    setColumns((prev) => {
      if (prev.includes(key)) {
        return prev.length > 1 ? prev.filter((c) => c !== key) : prev;
      }
      return [...prev, key];
    });
  }

  async function openWatchlistPicker(row: ScreenerRow) {
    if (watchlistPickerRow?.company_id === row.company_id) {
      setWatchlistPickerRow(null);
      return;
    }
    setWatchlistPickerRow(row);
    setWatchlistNotice(null);
    setNewScreenerName('');
    try {
      const res = await fetchWatchlists();
      setWatchlists(res.items);
    } catch {
      setWatchlists([]);
    }
  }

  async function handleAddToWatchlist(wl: WatchlistSummary, row: ScreenerRow) {
    if (!row.exchange || !row.symbol) return;
    try {
      await addWatchlistItem(wl.id, { exchange: row.exchange, symbol: row.symbol });
      setWatchlistNotice(`Added ${row.symbol} to ${wl.name}`);
      setWatchlistPickerRow(null);
    } catch (err: unknown) {
      setWatchlistNotice(err instanceof Error ? err.message : 'Failed to add to screener.');
    }
  }

  async function handleCreateAndAddScreener(event: React.FormEvent, row: ScreenerRow) {
    event.preventDefault();
    const cleaned = newScreenerName.trim();
    if (!cleaned || !row.exchange || !row.symbol) return;
    try {
      const created = await createWatchlist(cleaned);
      await addWatchlistItem(created.id, { exchange: row.exchange, symbol: row.symbol });
      setWatchlists((prev) => (prev ? [...prev, created] : [created]));
      setNewScreenerName('');
      setWatchlistNotice(`Created "${created.name}" and added ${row.symbol}`);
      setWatchlistPickerRow(null);
    } catch (err: unknown) {
      setWatchlistNotice(err instanceof Error ? err.message : 'Failed to create screener.');
    }
  }

  const activeCatalogMetric = catalogMap.get(draftMetric);
  const total = response?.total ?? 0;
  const startIdx = total === 0 ? 0 : offset + 1;
  const endIdx = Math.min(offset + PAGE_SIZE, total);
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  function goToPage(page: number) {
    const clamped = Math.max(1, Math.min(totalPages, page));
    setOffset((clamped - 1) * PAGE_SIZE);
  }

  function buildPageNumbers(current: number, maxPage: number): (number | 'ellipsis')[] {
    if (maxPage <= 7) {
      return Array.from({ length: maxPage }, (_, i) => i + 1);
    }
    const pages: (number | 'ellipsis')[] = [1];
    const windowStart = Math.max(2, current - 1);
    const windowEnd = Math.min(maxPage - 1, current + 1);
    if (windowStart > 2) pages.push('ellipsis');
    for (let p = windowStart; p <= windowEnd; p += 1) pages.push(p);
    if (windowEnd < maxPage - 1) pages.push('ellipsis');
    pages.push(maxPage);
    return pages;
  }

  const pageNumbers = buildPageNumbers(currentPage, totalPages);

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-1 flex-wrap items-center gap-2.5">
          <input
            type="search"
            aria-label="Filter companies by name or symbol"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Filter by symbol or company…"
            className="w-full rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-sm text-stone-900 placeholder:text-stone-400 focus:border-stone-500 focus:outline-none sm:w-56"
          />
          <select
            aria-label="Filter by sector"
            value={sector}
            onChange={(e) => {
              setSector(e.target.value);
              setOffset(0);
            }}
            className="w-full rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm text-stone-700 focus:border-stone-500 focus:outline-none sm:w-48"
          >
            <option value="">All sectors</option>
            {sectors.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
          <select
            aria-label="Filter by exchange"
            value={exchange}
            onChange={(e) => {
              setExchange(e.target.value as Exchange | '');
              setOffset(0);
            }}
            className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm text-stone-700 focus:border-stone-500 focus:outline-none"
          >
            <option value="">All exchanges</option>
            <option value="NSE">NSE</option>
            <option value="BSE">BSE</option>
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {enrichingCount > 0 && (
            <span
              role="status"
              className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-700"
            >
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-amber-500" />
              Fetching metrics ({enrichingCount})…
            </span>
          )}
          <button
            type="button"
            aria-expanded={showFilters}
            onClick={() => {
              setShowFilters((p) => !p);
              setShowColumns(false);
            }}
            className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
              showFilters || filters.length > 0
                ? 'border-stone-900 bg-stone-900 text-white'
                : 'border-stone-300 bg-white text-stone-700 hover:bg-stone-50'
            }`}
          >
            {filters.length > 0 ? `Filters (${filters.length})` : 'Filters'}
          </button>
          <button
            type="button"
            aria-expanded={showColumns}
            onClick={() => {
              setShowColumns((p) => !p);
              setShowFilters(false);
            }}
            className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
              showColumns
                ? 'border-stone-900 bg-stone-900 text-white'
                : 'border-stone-300 bg-white text-stone-700 hover:bg-stone-50'
            }`}
          >
            Columns ({columns.length})
          </button>
        </div>
      </div>

      {filters.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          {filters.map((flt, idx) => {
            const label = metricMeta(flt.metric).label;
            const rangeText =
              flt.op === 'between' ? `${flt.value} – ${flt.value_to}` : `${flt.op} ${flt.value}`;
            return (
              <span
                key={`${flt.metric}-${flt.op}-${idx}`}
                className="inline-flex items-center gap-1.5 rounded-full border border-stone-200 bg-white px-3 py-1 text-xs text-stone-700"
              >
                <span className="font-medium">{label}</span>
                <span className="text-stone-400">({flt.period_type ?? 'ttm'})</span>
                <span>{rangeText}</span>
                <button
                  type="button"
                  aria-label={`Remove ${label} filter`}
                  onClick={() => {
                    setFilters((prev) => prev.filter((_, i) => i !== idx));
                    setOffset(0);
                  }}
                  className="ml-0.5 text-stone-400 hover:text-stone-900"
                >
                  ×
                </button>
              </span>
            );
          })}
          <button
            type="button"
            onClick={() => {
              setFilters([]);
              setOffset(0);
            }}
            className="text-xs text-stone-500 underline hover:text-stone-800"
          >
            Clear all
          </button>
        </div>
      )}

      {showFilters && (
        <form
          onSubmit={handleAddFilter}
          className="flex flex-wrap items-end gap-3 rounded-xl border border-stone-200 bg-white p-4"
        >
          <label className="flex flex-col gap-1 text-xs text-stone-600">
            Metric
            <select
              value={draftMetric}
              onChange={(e) => handleDraftMetricChange(e.target.value)}
              className="rounded-md border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-stone-900"
            >
              {(catalog.length > 0
                ? catalog
                : Object.entries(FALLBACK_LABELS).map(([key, v]) => ({
                    key,
                    label: v.label,
                  }))
              ).map((m) => (
                <option key={m.key} value={m.key}>
                  {m.label}
                </option>
              ))}
            </select>
          </label>

          <label className="flex flex-col gap-1 text-xs text-stone-600">
            Period
            <select
              value={draftPeriod}
              onChange={(e) => setDraftPeriod(e.target.value as PeriodType)}
              className="rounded-md border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-stone-900"
            >
              {(activeCatalogMetric?.period_types ?? ['ttm', 'annual', 'quarterly']).map((p) => (
                <option key={p} value={p}>
                  {p.toUpperCase()}
                </option>
              ))}
            </select>
          </label>

          <label className="flex flex-col gap-1 text-xs text-stone-600">
            Operator
            <select
              value={draftOp}
              onChange={(e) => setDraftOp(e.target.value as FilterOperator)}
              className="rounded-md border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-stone-900"
            >
              {OPERATORS.map((op) => (
                <option key={op.value} value={op.value}>
                  {op.label}
                </option>
              ))}
            </select>
          </label>

          <label className="flex flex-col gap-1 text-xs text-stone-600">
            Value
            <input
              type="number"
              step="any"
              value={draftValue}
              onChange={(e) => setDraftValue(e.target.value)}
              placeholder={
                activeCatalogMetric?.format === 'percent' ? 'e.g. 0.15 for 15%' : 'Value'
              }
              className="w-36 rounded-md border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-stone-900"
            />
          </label>

          {draftOp === 'between' && (
            <label className="flex flex-col gap-1 text-xs text-stone-600">
              To
              <input
                type="number"
                step="any"
                value={draftValueTo}
                onChange={(e) => setDraftValueTo(e.target.value)}
                placeholder="Max value"
                className="w-32 rounded-md border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-stone-900"
              />
            </label>
          )}

          <button
            type="submit"
            className="rounded-md bg-stone-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-stone-800"
          >
            Add filter
          </button>
          {filterError && <p className="text-xs text-rose-600">{filterError}</p>}
        </form>
      )}

      {showColumns && (
        <div className="rounded-xl border border-stone-200 bg-white p-4">
          <p className="mb-2.5 text-xs font-medium text-stone-700">Visible metric columns</p>
          <div className="flex flex-wrap gap-2">
            {(catalog.length > 0
              ? catalog
              : Object.entries(FALLBACK_LABELS).map(([key, v]) => ({ key, label: v.label }))
            ).map((item) => {
              const checked = columns.includes(item.key);
              return (
                <button
                  key={item.key}
                  type="button"
                  aria-pressed={checked}
                  onClick={() => toggleColumn(item.key)}
                  className={`rounded-md border px-2.5 py-1 text-xs transition-colors ${
                    checked
                      ? 'border-stone-900 bg-stone-900 text-white'
                      : 'border-stone-200 bg-stone-50 text-stone-600 hover:bg-stone-100'
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {watchlistNotice && (
        <p role="status" className="text-xs font-medium text-emerald-700">
          {watchlistNotice}
        </p>
      )}

      <div className="overflow-hidden rounded-xl border border-stone-200 bg-white">
        {loading && (
          <p className="px-4 py-12 text-center text-sm text-stone-500">Loading stocks…</p>
        )}
        {!loading && error && (
          <p role="alert" className="px-4 py-12 text-center text-sm text-rose-600">
            {error}
          </p>
        )}
        {!loading && !error && response && response.rows.length === 0 && (
          <p className="px-4 py-12 text-center text-sm text-stone-500">
            No companies match the current filters.
          </p>
        )}

        {!loading && !error && response && response.rows.length > 0 && (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-stone-200 text-left text-sm">
              <thead className="bg-stone-50 text-xs font-medium text-stone-600">
                <tr>
                  <th className="sticky left-0 z-10 bg-stone-50 px-4 py-3">
                    <button
                      type="button"
                      onClick={() => handleSort('name')}
                      className="inline-flex items-center gap-1 hover:text-stone-900"
                    >
                      Company
                      {sortBy === 'name' && <span>{sortDir === 'asc' ? '↑' : '↓'}</span>}
                    </button>
                  </th>
                  <th className="px-3 py-3 text-right">Price</th>
                  {response.columns.map((colKey) => {
                    const meta = metricMeta(colKey);
                    const active = sortBy === colKey;
                    return (
                      <th key={colKey} className="whitespace-nowrap px-3 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => handleSort(colKey)}
                          className="inline-flex items-center gap-1 hover:text-stone-900"
                        >
                          {meta.label}
                          {active && <span>{sortDir === 'asc' ? '↑' : '↓'}</span>}
                        </button>
                      </th>
                    );
                  })}
                  <th className="px-3 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {response.rows.map((row) => (
                  <tr key={row.company_id} className="hover:bg-stone-50/70">
                    <td className="sticky left-0 bg-white px-4 py-3">
                      <div className="flex flex-col">
                        <Link
                          to={`/companies/${row.company_id}`}
                          className="font-medium text-stone-900 hover:underline"
                        >
                          {row.name}
                        </Link>
                        <div className="mt-0.5 flex items-center gap-2 text-xs text-stone-500">
                          {row.exchange && row.symbol && (
                            <Link
                              to={`/stocks/${row.exchange}/${row.symbol}`}
                              className="rounded bg-stone-100 px-1.5 py-0.5 text-[11px] font-medium text-stone-700 hover:bg-stone-200"
                            >
                              {row.exchange}:{row.symbol}
                            </Link>
                          )}
                          {row.sector && <span>{row.sector}</span>}
                        </div>
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-right tabular-nums">
                      <div className="font-medium text-stone-900">
                        {formatInr(row.latest_close)}
                      </div>
                      {row.latest_price_date && (
                        <div className="text-[11px] text-stone-400">
                          {formatDate(row.latest_price_date)}
                        </div>
                      )}
                    </td>
                    {response.columns.map((colKey) => {
                      const cell = row.metrics[colKey];
                      const meta = metricMeta(colKey);
                      const isNull = !cell || cell.value === null;
                      return (
                        <td
                          key={colKey}
                          title={isNull ? formatMissingReason(cell?.missing_reason) : undefined}
                          className={`whitespace-nowrap px-3 py-3 text-right tabular-nums ${
                            isNull ? 'text-stone-400' : 'text-stone-800'
                          }`}
                        >
                          {formatMetricValue(cell?.value ?? null, meta.format)}
                        </td>
                      );
                    })}
                    <td className="relative whitespace-nowrap px-3 py-3 text-right">
                      {row.exchange && row.symbol && (
                        <div className="inline-flex items-center gap-2">
                          <Link
                            to={`/stocks/${row.exchange}/${row.symbol}`}
                            className="text-xs font-medium text-stone-600 hover:text-stone-900"
                          >
                            Chart
                          </Link>
                          <button
                            type="button"
                            onClick={() => void openWatchlistPicker(row)}
                            className="rounded border border-stone-200 px-2 py-0.5 text-xs text-stone-600 hover:bg-stone-100 hover:text-stone-900"
                          >
                            + Screener
                          </button>
                        </div>
                      )}
                      {watchlistPickerRow?.company_id === row.company_id && (
                        <div className="absolute right-3 z-20 mt-1 w-60 rounded-lg border border-stone-200 bg-white py-1.5 text-left shadow-lg">
                          <div className="px-3 pb-1 text-[11px] font-medium uppercase tracking-wide text-stone-400">
                            Add to screener
                          </div>
                          {watchlists === null && (
                            <p className="px-3 py-2 text-xs text-stone-500">Loading…</p>
                          )}
                          {watchlists !== null && watchlists.length === 0 && (
                            <p className="px-3 py-1.5 text-xs text-stone-500">
                              No screeners yet. Create one below:
                            </p>
                          )}
                          {watchlists?.map((wl) => (
                            <button
                              key={wl.id}
                              type="button"
                              onClick={() => void handleAddToWatchlist(wl, row)}
                              className="block w-full px-3 py-1.5 text-left text-xs text-stone-700 hover:bg-stone-100"
                            >
                              {wl.name}
                            </button>
                          ))}
                          <form
                            onSubmit={(e) => void handleCreateAndAddScreener(e, row)}
                            className="mt-1 flex items-center gap-1.5 border-t border-stone-100 px-2 pt-2"
                          >
                            <input
                              type="text"
                              aria-label="New screener name"
                              value={newScreenerName}
                              onChange={(e) => setNewScreenerName(e.target.value)}
                              placeholder="New screener…"
                              className="min-w-0 flex-1 rounded border border-stone-300 px-2 py-1 text-xs text-stone-900 placeholder:text-stone-400 focus:border-stone-500 focus:outline-none"
                            />
                            <button
                              type="submit"
                              className="rounded bg-stone-900 px-2 py-1 text-[11px] font-medium text-white hover:bg-stone-800"
                            >
                              Add
                            </button>
                          </form>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {response && total > 0 && (
          <div className="flex flex-col gap-3 border-t border-stone-100 px-4 py-3 text-xs text-stone-500 sm:flex-row sm:items-center sm:justify-between">
            <span>
              Showing {startIdx.toLocaleString('en-IN')}–{endIdx.toLocaleString('en-IN')} of{' '}
              {total.toLocaleString('en-IN')}
            </span>

            <nav aria-label="Pagination" className="flex flex-wrap items-center gap-1">
              <button
                type="button"
                disabled={currentPage <= 1}
                onClick={() => goToPage(currentPage - 1)}
                className="rounded border border-stone-200 px-2.5 py-1 text-stone-700 hover:bg-stone-50 disabled:opacity-40"
              >
                Previous
              </button>
              {pageNumbers.map((entry, idx) =>
                entry === 'ellipsis' ? (
                  <span key={`ellipsis-${idx}`} className="px-1.5 text-stone-400">
                    …
                  </span>
                ) : (
                  <button
                    key={entry}
                    type="button"
                    aria-current={entry === currentPage ? 'page' : undefined}
                    onClick={() => goToPage(entry)}
                    className={`min-w-7 rounded border px-2 py-1 tabular-nums transition-colors ${
                      entry === currentPage
                        ? 'border-stone-900 bg-stone-900 font-medium text-white'
                        : 'border-stone-200 text-stone-700 hover:bg-stone-50'
                    }`}
                  >
                    {entry}
                  </button>
                ),
              )}
              <button
                type="button"
                disabled={currentPage >= totalPages}
                onClick={() => goToPage(currentPage + 1)}
                className="rounded border border-stone-200 px-2.5 py-1 text-stone-700 hover:bg-stone-50 disabled:opacity-40"
              >
                Next
              </button>
            </nav>

            {totalPages > 1 && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const parsed = Number.parseInt(pageJumpInput, 10);
                  if (Number.isFinite(parsed) && parsed >= 1) {
                    goToPage(parsed);
                    setPageJumpInput('');
                  }
                }}
                className="flex items-center gap-1.5"
              >
                <label htmlFor="page-jump" className="text-stone-400">
                  Go to
                </label>
                <input
                  id="page-jump"
                  type="number"
                  min={1}
                  max={totalPages}
                  value={pageJumpInput}
                  onChange={(e) => setPageJumpInput(e.target.value)}
                  placeholder={String(currentPage)}
                  className="w-14 rounded border border-stone-200 px-2 py-1 text-xs tabular-nums text-stone-800 focus:border-stone-500 focus:outline-none"
                />
              </form>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

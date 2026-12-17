import { useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ApiError } from '../api/client.ts';
import {
  fetchCompanyDetail,
  fetchCompanyMetrics,
  fetchCompanyStatements,
  type CompanyDetailResponse,
  type CompanyMetricsResponse,
  type CompanyStatementsResponse,
  type StatementType,
} from '../api/companies.ts';
import {
  fetchScreenerMetrics,
  type PeriodType,
  type ScreenerMetricCatalogItem,
} from '../api/screener.ts';
import {
  formatDate,
  formatInr,
  formatInrCrores,
  formatMetricValue,
  formatMissingReason,
  type MetricFormat,
} from '../utils/format.ts';

const STATEMENT_TABS: { value: StatementType; label: string }[] = [
  { value: 'income', label: 'Income Statement' },
  { value: 'balance_sheet', label: 'Balance Sheet' },
  { value: 'cash_flow', label: 'Cash Flow' },
];

const FALLBACK_FORMATS: Record<string, { label: string; format: MetricFormat }> = {
  market_cap: { label: 'Market Cap', format: 'currency_inr' },
  pe_ratio: { label: 'P/E', format: 'ratio' },
  pb_ratio: { label: 'P/B', format: 'ratio' },
  ev_to_ebitda: { label: 'EV / EBITDA', format: 'ratio' },
  roe: { label: 'ROE', format: 'percent' },
  roce: { label: 'ROCE', format: 'percent' },
  roa: { label: 'ROA', format: 'percent' },
  operating_margin: { label: 'Operating Margin', format: 'percent' },
  ebitda_margin: { label: 'EBITDA Margin', format: 'percent' },
  net_profit_margin: { label: 'Net Profit Margin', format: 'percent' },
  fcf_margin: { label: 'FCF Margin', format: 'percent' },
  cfo_to_net_income: { label: 'CFO / Net Income', format: 'ratio' },
  debt_to_equity: { label: 'Debt / Equity', format: 'ratio' },
  net_debt: { label: 'Net Debt', format: 'currency_inr' },
  current_ratio: { label: 'Current Ratio', format: 'ratio' },
  interest_coverage: { label: 'Interest Coverage', format: 'ratio' },
  revenue_growth_yoy: { label: 'Revenue Growth (YoY)', format: 'percent' },
  net_income_growth_yoy: { label: 'Net Income Growth (YoY)', format: 'percent' },
  revenue_cagr_3y: { label: 'Revenue 3Y CAGR', format: 'percent' },
  net_income_cagr_3y: { label: 'Net Income 3Y CAGR', format: 'percent' },
  revenue: { label: 'Revenue', format: 'currency_inr' },
  ebitda: { label: 'EBITDA', format: 'currency_inr' },
  net_income: { label: 'Net Income', format: 'currency_inr' },
  free_cash_flow: { label: 'Free Cash Flow', format: 'currency_inr' },
};

interface CompanyFetchState {
  id: number;
  detail: CompanyDetailResponse | null;
  statements: CompanyStatementsResponse | null;
  metrics: CompanyMetricsResponse | null;
  error: string | null;
}

/** Company fundamentals view: listings, derived ratios, and annual/quarterly financial statements. */
export function CompanyView() {
  const { companyId } = useParams<{ companyId: string }>();
  const parsedId = Number(companyId);
  const validId = Number.isInteger(parsedId) && parsedId > 0 ? parsedId : null;

  const [catalog, setCatalog] = useState<ScreenerMetricCatalogItem[]>([]);
  const [fetchState, setFetchState] = useState<CompanyFetchState | null>(null);

  const [activeTab, setActiveTab] = useState<'metrics' | 'statements'>('metrics');
  const [metricPeriodFilter, setMetricPeriodFilter] = useState<PeriodType | 'all'>('all');
  const [selectedStatement, setSelectedStatement] = useState<StatementType>('income');
  const [selectedStatementPeriod, setSelectedStatementPeriod] =
    useState<Exclude<PeriodType, 'ttm'>>('annual');

  useEffect(() => {
    const controller = new AbortController();
    fetchScreenerMetrics(controller.signal)
      .then((res) => setCatalog(res.items))
      .catch(() => {});
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (validId === null) return;

    const controller = new AbortController();
    Promise.all([
      fetchCompanyDetail(validId, controller.signal),
      fetchCompanyStatements(validId, { signal: controller.signal }),
      fetchCompanyMetrics(validId, { signal: controller.signal }),
    ])
      .then(([detail, statements, metrics]) => {
        setFetchState({ id: validId, detail, statements, metrics, error: null });
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        const message =
          err instanceof ApiError && err.status === 404
            ? `Company #${validId} was not found.`
            : 'Failed to load company fundamentals.';
        setFetchState({
          id: validId,
          detail: null,
          statements: null,
          metrics: null,
          error: message,
        });
      });

    return () => controller.abort();
  }, [validId]);

  const catalogMap = useMemo(() => {
    const map = new Map<string, ScreenerMetricCatalogItem>();
    for (const item of catalog) map.set(item.key, item);
    return map;
  }, [catalog]);

  function metricMeta(key: string): { label: string; format: MetricFormat } {
    const cat = catalogMap.get(key);
    if (cat) return { label: cat.label, format: cat.format };
    return FALLBACK_FORMATS[key] ?? { label: key, format: 'number' };
  }

  if (validId === null) {
    return (
      <div
        role="alert"
        className="rounded-xl border border-rose-200 bg-rose-50/70 p-6 text-sm text-rose-700"
      >
        Invalid company ID.
      </div>
    );
  }

  const loading = fetchState?.id !== validId;
  const detail = fetchState?.id === validId ? fetchState.detail : null;
  const statements = fetchState?.id === validId ? fetchState.statements : null;
  const metrics = fetchState?.id === validId ? fetchState.metrics : null;
  const error = fetchState?.id === validId ? fetchState.error : null;

  if (loading) {
    return (
      <div className="rounded-xl border border-stone-200 bg-white px-6 py-12 text-center text-sm text-stone-500">
        Loading company fundamentals…
      </div>
    );
  }

  if (error || !detail) {
    return (
      <div
        role="alert"
        className="rounded-xl border border-rose-200 bg-rose-50/70 p-6 text-sm text-rose-700"
      >
        {error ?? 'Company unavailable.'}
      </div>
    );
  }

  const filteredMetrics = (metrics?.metrics ?? []).filter(
    (m) => metricPeriodFilter === 'all' || m.period_type === metricPeriodFilter,
  );

  const activeTable = statements?.tables.find(
    (t) => t.statement === selectedStatement && t.period_type === selectedStatementPeriod,
  );

  const latestMetricEntries = Object.values(detail.latest_metrics);

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-stone-200 bg-white p-5 sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <h2 className="text-xl font-semibold tracking-tight text-stone-900">{detail.name}</h2>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-stone-500">
              {detail.sector && <span>{detail.sector}</span>}
              {detail.industry && <span>· {detail.industry}</span>}
              {detail.isin && <span className="font-mono">ISIN {detail.isin}</span>}
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            {detail.listings.map((item) => (
              <Link
                key={item.id}
                to={`/stocks/${item.exchange}/${item.symbol}`}
                className="flex items-center gap-2 rounded-lg border border-stone-200 bg-stone-50 px-3 py-1.5 text-xs hover:bg-stone-100"
              >
                <span className="font-semibold text-stone-900">
                  {item.exchange}:{item.symbol}
                </span>
                <span className="tabular-nums text-stone-600">{formatInr(item.latest_close)}</span>
                <span className="text-stone-400">Chart →</span>
              </Link>
            ))}
          </div>
        </div>

        <div className="mt-5 flex gap-2 border-t border-stone-100 pt-4">
          <button
            type="button"
            aria-pressed={activeTab === 'metrics'}
            onClick={() => setActiveTab('metrics')}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
              activeTab === 'metrics'
                ? 'bg-stone-900 text-white'
                : 'bg-stone-100 text-stone-600 hover:bg-stone-200 hover:text-stone-900'
            }`}
          >
            Overview & Metrics
          </button>
          <button
            type="button"
            aria-pressed={activeTab === 'statements'}
            onClick={() => setActiveTab('statements')}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
              activeTab === 'statements'
                ? 'bg-stone-900 text-white'
                : 'bg-stone-100 text-stone-600 hover:bg-stone-200 hover:text-stone-900'
            }`}
          >
            Financial Statements
          </button>
        </div>
      </section>

      {activeTab === 'metrics' && (
        <div className="space-y-6">
          {latestMetricEntries.length > 0 && (
            <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {latestMetricEntries.slice(0, 8).map((pt) => {
                const meta = metricMeta(pt.metric);
                const isNull = pt.value === null;
                return (
                  <div
                    key={pt.metric}
                    title={isNull ? formatMissingReason(pt.missing_reason) : undefined}
                    className="rounded-xl border border-stone-200 bg-white p-4"
                  >
                    <div className="flex items-center justify-between text-xs text-stone-500">
                      <span>{meta.label}</span>
                      <span>{pt.period_label}</span>
                    </div>
                    <p
                      className={`mt-1.5 text-lg font-semibold tabular-nums ${
                        isNull ? 'text-stone-400' : 'text-stone-900'
                      }`}
                    >
                      {formatMetricValue(pt.value, meta.format)}
                    </p>
                    {isNull && pt.missing_reason && (
                      <p className="mt-1 text-[11px] text-stone-400">
                        {formatMissingReason(pt.missing_reason)}
                      </p>
                    )}
                  </div>
                );
              })}
            </section>
          )}

          <section className="overflow-hidden rounded-xl border border-stone-200 bg-white">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-stone-100 px-5 py-3.5">
              <h3 className="text-sm font-semibold text-stone-900">Derived Metrics History</h3>
              <div className="flex gap-1">
                {(['all', 'ttm', 'annual', 'quarterly'] as const).map((p) => (
                  <button
                    key={p}
                    type="button"
                    aria-pressed={metricPeriodFilter === p}
                    onClick={() => setMetricPeriodFilter(p)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                      metricPeriodFilter === p
                        ? 'bg-stone-900 text-white'
                        : 'bg-stone-100 text-stone-600 hover:bg-stone-200'
                    }`}
                  >
                    {p === 'all' ? 'All' : p.toUpperCase()}
                  </button>
                ))}
              </div>
            </div>

            {filteredMetrics.length === 0 ? (
              <p className="px-5 py-10 text-center text-sm text-stone-500">
                No derived metrics stored for this period.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-stone-100 text-left text-sm">
                  <thead className="bg-stone-50 text-xs font-medium text-stone-600">
                    <tr>
                      <th className="px-5 py-2.5">Metric</th>
                      <th className="px-3 py-2.5">Type</th>
                      <th className="px-3 py-2.5">Period</th>
                      <th className="px-3 py-2.5">Period End</th>
                      <th className="px-5 py-2.5 text-right">Value</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-stone-100">
                    {filteredMetrics.map((m) => {
                      const meta = metricMeta(m.metric);
                      const isNull = m.value === null;
                      return (
                        <tr key={`${m.metric}-${m.period_type}-${m.period_end}`}>
                          <td className="px-5 py-2.5 font-medium text-stone-900">{meta.label}</td>
                          <td className="px-3 py-2.5 text-xs uppercase text-stone-500">
                            {m.period_type}
                          </td>
                          <td className="px-3 py-2.5 text-xs text-stone-700">{m.period_label}</td>
                          <td className="px-3 py-2.5 text-xs text-stone-500">
                            {formatDate(m.period_end)}
                          </td>
                          <td
                            title={isNull ? formatMissingReason(m.missing_reason) : undefined}
                            className={`px-5 py-2.5 text-right tabular-nums ${
                              isNull ? 'text-stone-400' : 'text-stone-900'
                            }`}
                          >
                            {formatMetricValue(m.value, meta.format)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}

      {activeTab === 'statements' && (
        <section className="overflow-hidden rounded-xl border border-stone-200 bg-white">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-stone-100 px-5 py-3.5">
            <div className="flex flex-wrap gap-1.5">
              {STATEMENT_TABS.map((tab) => (
                <button
                  key={tab.value}
                  type="button"
                  aria-pressed={selectedStatement === tab.value}
                  onClick={() => setSelectedStatement(tab.value)}
                  className={`rounded-md px-3 py-1 text-xs font-medium ${
                    selectedStatement === tab.value
                      ? 'bg-stone-900 text-white'
                      : 'bg-stone-100 text-stone-600 hover:bg-stone-200'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <span className="text-xs text-stone-400">₹ in Crores</span>
              <div className="inline-flex rounded-lg border border-stone-200 bg-stone-50 p-0.5">
                {(['annual', 'quarterly'] as const).map((p) => (
                  <button
                    key={p}
                    type="button"
                    aria-pressed={selectedStatementPeriod === p}
                    onClick={() => setSelectedStatementPeriod(p)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                      selectedStatementPeriod === p
                        ? 'bg-white text-stone-900 shadow-xs'
                        : 'text-stone-600 hover:text-stone-900'
                    }`}
                  >
                    {p === 'annual' ? 'Annual' : 'Quarterly'}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {!activeTable ? (
            <p className="px-5 py-12 text-center text-sm text-stone-500">
              No {selectedStatementPeriod} {selectedStatement.replace('_', ' ')} data stored.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-stone-100 text-left text-sm">
                <thead className="bg-stone-50 text-xs font-medium text-stone-600">
                  <tr>
                    <th className="sticky left-0 z-10 bg-stone-50 px-5 py-3">Line Item</th>
                    {activeTable.periods.map((period) => (
                      <th
                        key={period.period_end}
                        title={formatDate(period.period_end)}
                        className="whitespace-nowrap px-4 py-3 text-right"
                      >
                        {period.period_label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100">
                  {activeTable.rows.map((row) => (
                    <tr key={row.line_item} className="hover:bg-stone-50/60">
                      <td className="sticky left-0 bg-white px-5 py-2.5 font-medium text-stone-800">
                        {row.line_item}
                      </td>
                      {activeTable.periods.map((period) => {
                        const cell = row.cells[period.period_end];
                        const isNull = !cell || cell.value === null;
                        return (
                          <td
                            key={period.period_end}
                            title={
                              isNull
                                ? formatMissingReason(cell?.missing_reason)
                                : formatInr(cell.value)
                            }
                            className={`whitespace-nowrap px-4 py-2.5 text-right tabular-nums ${
                              isNull ? 'text-stone-400' : 'text-stone-800'
                            }`}
                          >
                            {formatInrCrores(cell?.value ?? null, { withUnit: false })}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}

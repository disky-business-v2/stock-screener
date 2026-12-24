import { apiGet, apiPost } from './client.ts';
import type { Exchange } from './listings.ts';
import type { MetricFormat } from '../utils/format.ts';

export type PeriodType = 'annual' | 'quarterly' | 'ttm';

export type FilterOperator = 'gt' | 'gte' | 'lt' | 'lte' | 'eq' | 'between';

export const DEFAULT_SCREENER_COLUMNS = [
  'market_cap',
  'pe_ratio',
  'pb_ratio',
  'roe',
  'roce',
] as const;

export interface ScreenerMetricCatalogItem {
  key: string;
  label: string;
  category: string;
  format: MetricFormat;
  period_types: PeriodType[];
  description: string;
}

export interface ScreenerMetricCatalogResponse {
  items: ScreenerMetricCatalogItem[];
}

export interface ScreenerFilter {
  metric: string;
  op: FilterOperator;
  value: number;
  value_to?: number | null;
  period_type?: PeriodType;
}

export interface ScreenerQueryRequest {
  filters?: ScreenerFilter[];
  sector?: string | null;
  exchange?: Exchange | null;
  query?: string | null;
  columns?: string[] | null;
  sort_by?: string;
  sort_period_type?: PeriodType;
  sort_dir?: 'asc' | 'desc';
  limit?: number;
  offset?: number;
}

export interface ScreenerCellValue {
  value: number | null;
  missing_reason: string | null;
  period_type?: PeriodType | null;
  period_end?: string | null;
}

export interface ScreenerRow {
  company_id: number;
  name: string;
  sector: string | null;
  industry: string | null;
  exchange: Exchange | null;
  symbol: string | null;
  latest_close: number | null;
  latest_price_date: string | null;
  metrics: Record<string, ScreenerCellValue>;
}

export interface ScreenerQueryResponse {
  total: number;
  limit: number;
  offset: number;
  columns: string[];
  rows: ScreenerRow[];
  latest_trading_day?: string | null;
}

export interface ScreenerSectorsResponse {
  items: string[];
}

export function fetchScreenerMetrics(signal?: AbortSignal): Promise<ScreenerMetricCatalogResponse> {
  return apiGet<ScreenerMetricCatalogResponse>('/screener/metrics', { signal });
}

export function fetchScreenerSectors(signal?: AbortSignal): Promise<ScreenerSectorsResponse> {
  return apiGet<ScreenerSectorsResponse>('/screener/sectors', { signal });
}

export interface ScreenerEnrichResponse {
  total: number;
  succeeded: number;
  failed: number;
  skipped_fresh?: number;
}

export function queryScreener(
  request: ScreenerQueryRequest,
  signal?: AbortSignal,
): Promise<ScreenerQueryResponse> {
  return apiPost<ScreenerQueryResponse>('/screener/query', request, { signal });
}

export function enrichScreenerSymbols(
  symbols: string[],
  signal?: AbortSignal,
): Promise<ScreenerEnrichResponse> {
  return apiPost<ScreenerEnrichResponse>('/screener/enrich', { symbols }, { signal });
}

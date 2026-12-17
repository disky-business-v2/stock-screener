import { apiGet } from './client.ts';

export type Exchange = 'NSE' | 'BSE';

export type ChartPeriod = 'MAX' | '10Y' | '5Y' | '3Y' | '1Y' | '6M' | '3M' | '1M' | '1W' | 'custom';

export type PriceInterval = 'daily' | 'weekly' | 'monthly';

export type CorporateActionType = 'split' | 'dividend';

export const PRESET_PERIODS: readonly Exclude<ChartPeriod, 'custom'>[] = [
  '1W',
  '1M',
  '3M',
  '6M',
  '1Y',
  '3Y',
  '5Y',
  '10Y',
  'MAX',
];

export const PRICE_INTERVALS: readonly { value: PriceInterval; label: string }[] = [
  { value: 'daily', label: 'Daily' },
  { value: 'weekly', label: 'Weekly' },
  { value: 'monthly', label: 'Monthly' },
];

export interface ListingSummary {
  id: number;
  company_id: number;
  exchange: Exchange;
  symbol: string;
  company_name: string;
  currency: string;
  is_active: boolean;
}

export interface ListingSearchItem extends ListingSummary {
  sector: string | null;
  industry: string | null;
}

export interface ListingSearchResponse {
  items: ListingSearchItem[];
}

export interface PriceCoverageSummary {
  first_date: string | null;
  last_date: string | null;
  bar_count: number;
  last_fetched_at: string | null;
  adjusted_through: string | null;
  needs_backfill: boolean;
}

export interface PriceRangeMetadata {
  period: ChartPeriod;
  interval: PriceInterval;
  requested_start: string | null;
  requested_end: string | null;
  effective_start: string | null;
  effective_end: string | null;
  truncated: boolean;
}

export interface PriceBarResponse {
  date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  adj_close: number | null;
  volume: number | null;
}

export interface ListingPricesResponse {
  listing: ListingSummary;
  coverage: PriceCoverageSummary;
  range: PriceRangeMetadata;
  bars: PriceBarResponse[];
}

export interface CorporateActionResponse {
  ex_date: string;
  action_type: CorporateActionType;
  value: number;
}

export interface ListingCorporateActionsResponse {
  listing: ListingSummary;
  actions: CorporateActionResponse[];
}

export interface ListingPricesQuery {
  period?: ChartPeriod;
  interval?: PriceInterval;
  start?: string;
  end?: string;
  signal?: AbortSignal;
}

export function searchListings(
  query: string,
  options?: { limit?: number; signal?: AbortSignal },
): Promise<ListingSearchResponse> {
  const params = new URLSearchParams();
  params.set('q', query.trim());
  if (options?.limit !== undefined) {
    params.set('limit', String(options.limit));
  }
  return apiGet<ListingSearchResponse>(`/listings/search?${params.toString()}`, {
    signal: options?.signal,
  });
}

export function fetchListingPrices(
  exchange: Exchange,
  symbol: string,
  query: ListingPricesQuery = {},
): Promise<ListingPricesResponse> {
  const params = new URLSearchParams();
  const hasCustomDates = Boolean(query.start || query.end);
  if (hasCustomDates) {
    params.set('period', 'custom');
    if (query.start) params.set('start', query.start);
    if (query.end) params.set('end', query.end);
  } else if (query.period) {
    params.set('period', query.period);
  }
  if (query.interval) {
    params.set('interval', query.interval);
  }

  const encodedSymbol = encodeURIComponent(symbol.trim().toUpperCase());
  const qs = params.toString();
  const path = qs
    ? `/listings/${exchange}/${encodedSymbol}/prices?${qs}`
    : `/listings/${exchange}/${encodedSymbol}/prices`;
  return apiGet<ListingPricesResponse>(path, { signal: query.signal });
}

export function fetchCorporateActions(
  exchange: Exchange,
  symbol: string,
  signal?: AbortSignal,
): Promise<ListingCorporateActionsResponse> {
  const encodedSymbol = encodeURIComponent(symbol.trim().toUpperCase());
  return apiGet<ListingCorporateActionsResponse>(
    `/listings/${exchange}/${encodedSymbol}/corporate-actions`,
    { signal },
  );
}

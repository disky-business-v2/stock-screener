import { apiGet } from './client.ts';

export type Exchange = 'NSE' | 'BSE';

export type ChartPeriod = 'MAX' | '10Y' | '5Y' | '3Y' | '1Y' | '6M' | '3M' | '1M' | '1W' | 'custom';

export type PriceInterval = 'daily' | 'weekly' | 'monthly';

export type PriceBasis = 'adj_close' | 'close';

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

export interface TechnicalBarResponse {
  date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  volume: number | null;
  sma_20: number | null;
  sma_50: number | null;
  sma_100: number | null;
  sma_200: number | null;
  ema_20: number | null;
  ema_50: number | null;
  ema_200: number | null;
  bb_upper: number | null;
  bb_middle: number | null;
  bb_lower: number | null;
  bb_bandwidth: number | null;
  supertrend: number | null;
  supertrend_direction: number | null;
  rsi_14: number | null;
  macd: number | null;
  macd_signal: number | null;
  macd_hist: number | null;
  adx_14: number | null;
  plus_di_14: number | null;
  minus_di_14: number | null;
  atr_14: number | null;
  atr_pct: number | null;
  volume_sma_20: number | null;
  relative_volume: number | null;
  obv: number | null;
  obv_sma_20: number | null;
  cmf_20: number | null;
  drawdown_pct: number | null;
}

export interface MovingAverageStatusResponse {
  key: string;
  label: string;
  kind: string;
  period: number;
  value: number | null;
  pct_diff: number | null;
  slope: string | null;
  position: string | null;
}

export interface TechnicalSummaryResponse {
  latest_price: number | null;
  latest_date: string | null;
  trend_regime: string;
  golden_cross: boolean | null;
  supertrend_signal: string | null;
  rsi_14: number | null;
  weekly_rsi_14: number | null;
  macd: number | null;
  macd_signal: number | null;
  macd_hist: number | null;
  adx_14: number | null;
  plus_di_14: number | null;
  minus_di_14: number | null;
  atr_14: number | null;
  atr_pct: number | null;
  volume: number | null;
  volume_sma_20: number | null;
  relative_volume: number | null;
  obv_trend: string | null;
  cmf_20: number | null;
  high_52w: number | null;
  low_52w: number | null;
  pct_from_52w_high: number | null;
  pct_from_52w_low: number | null;
  ath_price: number | null;
  ath_date: string | null;
  drawdown_from_ath_pct: number | null;
  return_3m: number | null;
  return_6m: number | null;
  return_1y: number | null;
  return_3y_cagr: number | null;
  annualized_volatility_1y: number | null;
  moving_averages: MovingAverageStatusResponse[];
}

export interface ListingTechnicalsResponse {
  listing: ListingSummary;
  coverage: PriceCoverageSummary;
  range: PriceRangeMetadata;
  price_basis: PriceBasis;
  summary: TechnicalSummaryResponse;
  bars: TechnicalBarResponse[];
}

export interface ListingTechnicalsQuery extends ListingPricesQuery {
  priceBasis?: PriceBasis;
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

export function fetchListingTechnicals(
  exchange: Exchange,
  symbol: string,
  query: ListingTechnicalsQuery = {},
): Promise<ListingTechnicalsResponse> {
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
  if (query.priceBasis) {
    params.set('price_basis', query.priceBasis);
  }

  const encodedSymbol = encodeURIComponent(symbol.trim().toUpperCase());
  const qs = params.toString();
  const path = qs
    ? `/listings/${exchange}/${encodedSymbol}/technicals?${qs}`
    : `/listings/${exchange}/${encodedSymbol}/technicals`;
  return apiGet<ListingTechnicalsResponse>(path, { signal: query.signal });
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

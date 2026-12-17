import { apiDelete, apiGet, apiPatch, apiPost } from './client.ts';
import type { Exchange } from './listings.ts';
import type { ScreenerCellValue } from './screener.ts';

export interface WatchlistSummary {
  id: number;
  name: string;
  created_at: string;
  item_count: number;
  listing_ids: number[];
}

export interface WatchlistListResponse {
  items: WatchlistSummary[];
}

export interface WatchlistItemResponse {
  listing_id: number;
  company_id: number;
  exchange: Exchange;
  symbol: string;
  company_name: string;
  sector: string | null;
  industry: string | null;
  currency: string;
  is_active: boolean;
  added_at: string;
  latest_close: number | null;
  latest_price_date: string | null;
  previous_close: number | null;
  change: number | null;
  change_pct: number | null;
  metrics: Record<string, ScreenerCellValue>;
}

export interface WatchlistDetailResponse {
  id: number;
  name: string;
  created_at: string;
  items: WatchlistItemResponse[];
}

export type WatchlistAddItemPayload =
  { listing_id: number } | { exchange: Exchange; symbol: string };

export function fetchWatchlists(signal?: AbortSignal): Promise<WatchlistListResponse> {
  return apiGet<WatchlistListResponse>('/watchlists', { signal });
}

export function createWatchlist(name: string): Promise<WatchlistSummary> {
  return apiPost<WatchlistSummary>('/watchlists', { name });
}

export function fetchWatchlistDetail(
  watchlistId: number,
  signal?: AbortSignal,
): Promise<WatchlistDetailResponse> {
  return apiGet<WatchlistDetailResponse>(`/watchlists/${watchlistId}`, { signal });
}

export function renameWatchlist(watchlistId: number, name: string): Promise<WatchlistSummary> {
  return apiPatch<WatchlistSummary>(`/watchlists/${watchlistId}`, { name });
}

export function deleteWatchlist(watchlistId: number): Promise<void> {
  return apiDelete(`/watchlists/${watchlistId}`);
}

export function addWatchlistItem(
  watchlistId: number,
  payload: WatchlistAddItemPayload,
): Promise<WatchlistItemResponse> {
  return apiPost<WatchlistItemResponse>(`/watchlists/${watchlistId}/items`, payload);
}

export function removeWatchlistItem(watchlistId: number, listingId: number): Promise<void> {
  return apiDelete(`/watchlists/${watchlistId}/items/${listingId}`);
}

import { describe, expect, it, vi } from 'vitest';
import { fetchCompanyDetail, fetchCompanyMetrics, fetchCompanyStatements } from './companies.ts';
import { fetchScreenerMetrics, queryScreener } from './screener.ts';
import {
  addWatchlistItem,
  createWatchlist,
  deleteWatchlist,
  fetchWatchlistDetail,
  fetchWatchlists,
  removeWatchlistItem,
  renameWatchlist,
} from './watchlists.ts';

describe('screener, companies and watchlists API clients', () => {
  it('calls screener catalog and query endpoints', async () => {
    const fetchMock = vi.fn(() => Promise.resolve(Response.json({ items: [] })));
    vi.stubGlobal('fetch', fetchMock);

    await fetchScreenerMetrics();
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/screener/metrics', expect.any(Object));

    await queryScreener({ sector: 'IT', limit: 25 });
    expect(fetchMock).toHaveBeenLastCalledWith(
      '/api/v1/screener/query',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ sector: 'IT', limit: 25 }),
      }),
    );
  });

  it('calls company detail, statements, and metrics endpoints', async () => {
    const fetchMock = vi.fn(() => Promise.resolve(Response.json({})));
    vi.stubGlobal('fetch', fetchMock);

    await fetchCompanyDetail(42);
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/companies/42', expect.any(Object));

    await fetchCompanyStatements(42, { statement: 'income', periodType: 'annual' });
    expect(fetchMock).toHaveBeenLastCalledWith(
      '/api/v1/companies/42/statements?statement=income&period_type=annual',
      expect.any(Object),
    );

    await fetchCompanyMetrics(42, { periodType: 'ttm' });
    expect(fetchMock).toHaveBeenLastCalledWith(
      '/api/v1/companies/42/metrics?period_type=ttm',
      expect.any(Object),
    );
  });

  it('calls watchlist CRUD and item endpoints', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(Response.json({ items: [] }))
      .mockResolvedValueOnce(Response.json({ id: 1, name: 'Core' }))
      .mockResolvedValueOnce(Response.json({ id: 1, name: 'Core', items: [] }))
      .mockResolvedValueOnce(Response.json({ id: 1, name: 'Alpha' }))
      .mockResolvedValueOnce(Response.json({ listing_id: 5 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal('fetch', fetchMock);

    await fetchWatchlists();
    await createWatchlist('Core');
    await fetchWatchlistDetail(1);
    await renameWatchlist(1, 'Alpha');
    await addWatchlistItem(1, { exchange: 'NSE', symbol: 'TCS' });
    await removeWatchlistItem(1, 5);
    await deleteWatchlist(1);

    expect(fetchMock).toHaveBeenNthCalledWith(1, '/api/v1/watchlists', expect.any(Object));
    expect(fetchMock).toHaveBeenNthCalledWith(
      5,
      '/api/v1/watchlists/1/items',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ exchange: 'NSE', symbol: 'TCS' }),
      }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      6,
      '/api/v1/watchlists/1/items/5',
      expect.objectContaining({ method: 'DELETE' }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      7,
      '/api/v1/watchlists/1',
      expect.objectContaining({ method: 'DELETE' }),
    );
  });
});

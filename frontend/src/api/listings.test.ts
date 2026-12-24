import { describe, expect, it, vi } from 'vitest';
import {
  fetchCorporateActions,
  fetchListingPrices,
  fetchListingTechnicals,
  searchListings,
} from './listings.ts';

describe('listings API client', () => {
  it('searches listings with trimmed query and limit', async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({ items: [] }));
    vi.stubGlobal('fetch', fetchMock);

    await searchListings('  rel  ', { limit: 10 });
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/listings/search?q=rel&limit=10',
      expect.any(Object),
    );
  });

  it('fetches preset period prices with normalized symbol', async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({ bars: [] }));
    vi.stubGlobal('fetch', fetchMock);

    await fetchListingPrices('NSE', ' reliance ', { period: '5Y', interval: 'weekly' });
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/listings/NSE/RELIANCE/prices?period=5Y&interval=weekly',
      expect.any(Object),
    );
  });

  it('fetches custom date range prices with period=custom', async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({ bars: [] }));
    vi.stubGlobal('fetch', fetchMock);

    await fetchListingPrices('BSE', 'tcs', {
      interval: 'daily',
      start: '2025-01-01',
      end: '2025-12-31',
    });
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/listings/BSE/TCS/prices?period=custom&start=2025-01-01&end=2025-12-31&interval=daily',
      expect.any(Object),
    );
  });

  it('fetches corporate actions for a listing', async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({ actions: [] }));
    vi.stubGlobal('fetch', fetchMock);

    await fetchCorporateActions('NSE', 'infy');
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/listings/NSE/INFY/corporate-actions',
      expect.any(Object),
    );
  });

  it('fetches technical analysis with period, interval, and price basis', async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({ bars: [] }));
    vi.stubGlobal('fetch', fetchMock);

    await fetchListingTechnicals('NSE', 'infy', {
      period: '3Y',
      interval: 'weekly',
      priceBasis: 'close',
    });
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/listings/NSE/INFY/technicals?period=3Y&interval=weekly&price_basis=close',
      expect.any(Object),
    );
  });
});

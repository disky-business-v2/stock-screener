import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { ScreenerView } from './ScreenerView.tsx';

const CATALOG = {
  items: [
    {
      key: 'market_cap',
      label: 'Market Cap',
      category: 'Valuation',
      format: 'currency_inr',
      period_types: ['ttm', 'annual'],
      description: 'Market capitalization',
    },
    {
      key: 'pe_ratio',
      label: 'P/E',
      category: 'Valuation',
      format: 'ratio',
      period_types: ['ttm', 'annual'],
      description: 'Price to earnings',
    },
    {
      key: 'roe',
      label: 'ROE',
      category: 'Returns',
      format: 'percent',
      period_types: ['ttm', 'annual'],
      description: 'Return on equity',
    },
  ],
};

const QUERY_RESPONSE = {
  total: 2,
  limit: 25,
  offset: 0,
  columns: ['market_cap', 'pe_ratio', 'roe'],
  rows: [
    {
      company_id: 1,
      name: 'Reliance Industries Ltd',
      sector: 'Energy',
      industry: 'Oil & Gas',
      exchange: 'NSE',
      symbol: 'RELIANCE',
      latest_close: 1470,
      latest_price_date: '2026-03-31',
      metrics: {
        market_cap: {
          value: 2e12,
          missing_reason: null,
          period_type: 'ttm',
          period_end: '2026-03-31',
        },
        pe_ratio: {
          value: 24.5,
          missing_reason: null,
          period_type: 'ttm',
          period_end: '2026-03-31',
        },
        roe: { value: 0.145, missing_reason: null, period_type: 'ttm', period_end: '2026-03-31' },
      },
    },
    {
      company_id: 2,
      name: 'Gamma Loss Ltd',
      sector: 'IT',
      industry: null,
      exchange: 'BSE',
      symbol: 'GAMMA',
      latest_close: null,
      latest_price_date: null,
      metrics: {
        market_cap: {
          value: 1e9,
          missing_reason: null,
          period_type: 'ttm',
          period_end: '2026-03-31',
        },
        pe_ratio: {
          value: null,
          missing_reason: 'non_positive_earnings',
          period_type: 'ttm',
          period_end: '2026-03-31',
        },
        roe: {
          value: null,
          missing_reason: 'negative_equity',
          period_type: 'ttm',
          period_end: '2026-03-31',
        },
      },
    },
  ],
};

describe('ScreenerView', () => {
  it('renders rows with Indian formatting and missing reasons, and submits filters', async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn((url: string, init?: RequestInit) => {
      void init;
      if (url === '/api/v1/screener/metrics') {
        return Promise.resolve(Response.json(CATALOG));
      }
      if (url === '/api/v1/screener/sectors') {
        return Promise.resolve(Response.json({ items: ['Energy', 'Technology'] }));
      }
      return Promise.resolve(Response.json(QUERY_RESPONSE));
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter>
        <ScreenerView />
      </MemoryRouter>,
    );

    expect(await screen.findByText('Reliance Industries Ltd')).toBeInTheDocument();
    expect(screen.getByText('₹1,470.00')).toBeInTheDocument();
    expect(screen.getByText('14.50%')).toBeInTheDocument();
    expect(screen.getByTitle('Shareholders’ equity is negative or zero')).toBeInTheDocument();

    // Open filter panel and add ROE >= 0.15
    await user.click(screen.getByRole('button', { name: 'Filters' }));
    await user.type(screen.getByPlaceholderText(/Value/i), '20');
    await user.click(screen.getByRole('button', { name: 'Add filter' }));

    await waitFor(() => {
      const lastCall = fetchMock.mock.calls.at(-1);
      expect(lastCall?.[0]).toBe('/api/v1/screener/query');
      const body = JSON.parse(String(lastCall?.[1]?.body));
      expect(body.filters).toEqual([
        { metric: 'pe_ratio', op: 'lte', value: 20, value_to: null, period_type: 'ttm' },
      ]);
    });
  });

  it('adds a row listing to an existing watchlist', async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn((url: string) => {
      if (url === '/api/v1/screener/metrics') return Promise.resolve(Response.json(CATALOG));
      if (url === '/api/v1/screener/sectors') {
        return Promise.resolve(Response.json({ items: ['Energy', 'Technology'] }));
      }
      if (url === '/api/v1/screener/query') return Promise.resolve(Response.json(QUERY_RESPONSE));
      if (url === '/api/v1/watchlists') {
        return Promise.resolve(
          Response.json({
            items: [
              {
                id: 7,
                name: 'Core',
                created_at: '2026-01-01T00:00:00Z',
                item_count: 0,
                listing_ids: [],
              },
            ],
          }),
        );
      }
      return Promise.resolve(Response.json({ listing_id: 1 }));
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter>
        <ScreenerView />
      </MemoryRouter>,
    );

    const buttons = await screen.findAllByRole('button', { name: '+ Screener' });
    await user.click(buttons[0]!);
    await user.click(await screen.findByRole('button', { name: 'Core' }));

    expect(await screen.findByText('Added RELIANCE to Core')).toBeInTheDocument();
  });

  it('refreshes stale NSE rows whose latest_price_date is older than latest_trading_day', async () => {
    const staleResponse = {
      ...QUERY_RESPONSE,
      latest_trading_day: '2026-12-24',
    };
    const fetchMock = vi.fn((url: string) => {
      if (url === '/api/v1/screener/metrics') return Promise.resolve(Response.json(CATALOG));
      if (url === '/api/v1/screener/sectors') {
        return Promise.resolve(Response.json({ items: ['Energy', 'Technology'] }));
      }
      if (url === '/api/v1/screener/enrich') {
        return Promise.resolve(
          Response.json({ total: 1, succeeded: 0, failed: 0, skipped_fresh: 1 }),
        );
      }
      return Promise.resolve(Response.json(staleResponse));
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter>
        <ScreenerView />
      </MemoryRouter>,
    );

    await waitFor(() => {
      const enrichCall = fetchMock.mock.calls.find(([url]) => url === '/api/v1/screener/enrich');
      expect(enrichCall).toBeDefined();
    });
  });
});

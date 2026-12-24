import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { WatchlistsView } from './WatchlistsView.tsx';

const SUMMARY = {
  id: 1,
  name: 'Core Picks',
  created_at: '2026-01-01T00:00:00Z',
  item_count: 1,
  listing_ids: [10],
};

const DETAIL = {
  id: 1,
  name: 'Core Picks',
  created_at: '2026-01-01T00:00:00Z',
  items: [
    {
      listing_id: 10,
      company_id: 1,
      exchange: 'NSE',
      symbol: 'RELIANCE',
      company_name: 'Reliance Industries Ltd',
      sector: 'Energy',
      industry: 'Oil & Gas',
      currency: 'INR',
      is_active: true,
      added_at: '2026-01-01T00:00:00Z',
      latest_close: 1470,
      latest_price_date: '2026-03-31',
      previous_close: 1400,
      change: 70,
      change_pct: 0.05,
      metrics: {
        market_cap: { value: 2e12, missing_reason: null },
        pe_ratio: { value: 24.5, missing_reason: null },
        pb_ratio: { value: 2.1, missing_reason: null },
        roe: { value: 0.145, missing_reason: null },
        roce: { value: 0.12, missing_reason: null },
        revenue_growth_yoy: { value: null, missing_reason: 'not_computed' },
        debt_to_equity: { value: 0.4, missing_reason: null },
      },
    },
  ],
};

describe('WatchlistsView', () => {
  it('creates a watchlist, displays item snapshots, and removes items', async () => {
    const user = userEvent.setup();
    let lists = [SUMMARY];
    let items = [...DETAIL.items];

    const fetchMock = vi.fn((url: string, init?: RequestInit) => {
      if (url === '/api/v1/watchlists' && (!init?.method || init.method === 'GET')) {
        return Promise.resolve(Response.json({ items: lists }));
      }
      if (url === '/api/v1/watchlists' && init?.method === 'POST') {
        const created = {
          id: 2,
          name: 'IT Picks',
          created_at: '2026-01-02T00:00:00Z',
          item_count: 0,
          listing_ids: [],
        };
        lists = [...lists, created];
        return Promise.resolve(Response.json(created, { status: 201 }));
      }
      if (url === '/api/v1/watchlists/1') {
        return Promise.resolve(Response.json({ ...DETAIL, items }));
      }
      if (url === '/api/v1/watchlists/2') {
        return Promise.resolve(
          Response.json({ id: 2, name: 'IT Picks', created_at: '2026-01-02T00:00:00Z', items: [] }),
        );
      }
      if (url === '/api/v1/watchlists/1/items/10' && init?.method === 'DELETE') {
        items = [];
        return Promise.resolve(new Response(null, { status: 204 }));
      }
      return Promise.resolve(new Response('not found', { status: 404 }));
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter>
        <WatchlistsView />
      </MemoryRouter>,
    );

    expect(await screen.findByText('Reliance Industries Ltd')).toBeInTheDocument();
    expect(screen.getByText('+₹70.00 (+5.00%)')).toBeInTheDocument();

    // Remove item
    await user.click(screen.getByRole('button', { name: 'Remove' }));
    expect(
      await screen.findByText(
        'This screener is empty. Search for a stock above or add stocks from All Stocks.',
      ),
    ).toBeInTheDocument();

    // Create new screener
    await user.type(screen.getByLabelText('New screener name'), 'IT Picks');
    await user.click(screen.getByRole('button', { name: '+ Create' }));
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'IT Picks' })).toBeInTheDocument();
    });
  });
});

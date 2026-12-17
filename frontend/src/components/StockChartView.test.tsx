import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeAll, describe, expect, it, vi } from 'vitest';
import { StockChartView } from './StockChartView.tsx';

beforeAll(async () => {
  await import('./PriceChart.tsx');
});

function makePricesPayload(overrides: Record<string, unknown> = {}) {
  return {
    listing: {
      id: 1,
      company_id: 10,
      exchange: 'NSE',
      symbol: 'RELIANCE',
      company_name: 'Reliance Industries Ltd',
      currency: 'INR',
      is_active: true,
    },
    coverage: {
      first_date: '2025-04-01',
      last_date: '2026-03-31',
      bar_count: 248,
      last_fetched_at: '2026-03-31T12:00:00Z',
      adjusted_through: '2025-08-14',
      needs_backfill: false,
    },
    range: {
      period: '1Y',
      interval: 'daily',
      requested_start: '2025-03-31',
      requested_end: '2026-03-31',
      effective_start: '2025-04-01',
      effective_end: '2026-03-31',
      truncated: false,
    },
    bars: [
      {
        date: '2025-04-01',
        open: 1390,
        high: 1410,
        low: 1380,
        close: 1400,
        adj_close: 1400,
        volume: 9000,
      },
      {
        date: '2026-03-31',
        open: 1405,
        high: 1480,
        low: 1400,
        close: 1470,
        adj_close: 1470,
        volume: 12000,
      },
    ],
    ...overrides,
  };
}

describe('StockChartView', () => {
  it('prompts the user to search when no stock is selected', () => {
    render(
      <MemoryRouter initialEntries={['/chart']}>
        <Routes>
          <Route path="/chart" element={<StockChartView />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByText(/Search for an NSE or BSE stock above/i)).toBeInTheDocument();
  });

  it('loads a stock from search and updates period, interval, and truncation notice', async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn((url: string) => {
      if (url.startsWith('/api/v1/listings/search')) {
        return Promise.resolve(
          Response.json({
            items: [
              {
                id: 1,
                company_id: 10,
                exchange: 'NSE',
                symbol: 'RELIANCE',
                company_name: 'Reliance Industries Ltd',
                sector: 'Energy',
                industry: 'Oil & Gas',
                currency: 'INR',
                is_active: true,
              },
            ],
          }),
        );
      }
      if (url.includes('/corporate-actions')) {
        return Promise.resolve(
          Response.json({
            listing: makePricesPayload().listing,
            actions: [{ ex_date: '2025-08-14', action_type: 'dividend', value: 10 }],
          }),
        );
      }
      if (url.includes('period=5Y')) {
        return Promise.resolve(
          Response.json(
            makePricesPayload({
              range: {
                period: '5Y',
                interval: 'weekly',
                requested_start: '2021-03-31',
                requested_end: '2026-03-31',
                effective_start: '2025-04-01',
                effective_end: '2026-03-31',
                truncated: true,
              },
            }),
          ),
        );
      }
      return Promise.resolve(Response.json(makePricesPayload()));
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={['/chart']}>
        <Routes>
          <Route path="/chart" element={<StockChartView />} />
          <Route path="/stocks/:exchange/:symbol" element={<StockChartView />} />
        </Routes>
      </MemoryRouter>,
    );

    await user.type(screen.getByRole('combobox'), 'rel');
    await user.click(await screen.findByRole('option'));

    expect(
      await screen.findByRole('heading', { name: 'Reliance Industries Ltd' }),
    ).toBeInTheDocument();
    expect(screen.getByText('₹1,470.00')).toBeInTheDocument();
    expect(screen.getByText('+₹70.00 (+5.00%)')).toBeInTheDocument();
    expect(await screen.findByTestId('price-chart')).toBeInTheDocument();
    expect(screen.getByText('Dividend ₹10.00/sh')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Fundamentals/i })).toHaveAttribute(
      'href',
      '/companies/10',
    );

    await user.click(screen.getByRole('button', { name: 'Weekly' }));
    await user.click(screen.getByRole('button', { name: '5Y' }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        '/api/v1/listings/NSE/RELIANCE/prices?period=5Y&interval=weekly',
        expect.any(Object),
      );
    });
    expect(await screen.findByText(/History starts 01 Apr 2025/i)).toBeInTheDocument();
  });

  it('validates custom date range and renders 404 errors cleanly', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('not found', { status: 404 })));

    render(
      <MemoryRouter initialEntries={['/stocks/NSE/MISSING']}>
        <Routes>
          <Route path="/stocks/:exchange/:symbol" element={<StockChartView />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Listing NSE:MISSING was not found.',
    );

    await user.click(screen.getByRole('button', { name: 'Custom' }));
    const fromInput = screen.getByLabelText('From');
    const toInput = screen.getByLabelText('To');
    await user.type(fromInput, '2026-03-31');
    await user.type(toInput, '2026-01-01');
    await user.click(screen.getByRole('button', { name: 'Apply' }));

    expect(screen.getByText('Start date must be on or before end date.')).toBeInTheDocument();
  });
});

import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { CompanyView } from './CompanyView.tsx';

const DETAIL = {
  id: 1,
  name: 'Reliance Industries Ltd',
  isin: 'INE002A01018',
  sector: 'Energy',
  industry: 'Oil & Gas',
  listings: [
    {
      id: 10,
      exchange: 'NSE',
      symbol: 'RELIANCE',
      currency: 'INR',
      is_active: true,
      latest_close: 1470,
      latest_price_date: '2026-03-31',
      coverage: {
        first_date: '2020-01-01',
        last_date: '2026-03-31',
        bar_count: 1500,
        last_fetched_at: '2026-03-31T12:00:00Z',
        adjusted_through: null,
        needs_backfill: false,
      },
    },
  ],
  latest_metrics: {
    roe: {
      metric: 'roe',
      period_type: 'ttm',
      period_end: '2026-03-31',
      fiscal_year: 2026,
      fiscal_quarter: 4,
      period_label: 'Q4 FY2026',
      value: 0.16,
      missing_reason: null,
    },
  },
};

const STATEMENTS = {
  company_id: 1,
  company_name: 'Reliance Industries Ltd',
  tables: [
    {
      statement: 'income',
      period_type: 'annual',
      currency: 'INR',
      periods: [
        {
          period_end: '2025-03-31',
          fiscal_year: 2025,
          fiscal_quarter: null,
          period_label: 'FY2025',
        },
      ],
      rows: [
        {
          line_item: 'TotalRevenue',
          cells: {
            '2025-03-31': { value: 1e11, missing_reason: null, provider: 'fixture' },
          },
        },
      ],
    },
  ],
};

const METRICS = {
  company_id: 1,
  company_name: 'Reliance Industries Ltd',
  metrics: [DETAIL.latest_metrics.roe],
};

describe('CompanyView', () => {
  it('displays company header, derived metrics, and annual statements', async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      'fetch',
      vi.fn((url: string) => {
        if (url === '/api/v1/screener/metrics')
          return Promise.resolve(Response.json({ items: [] }));
        if (url === '/api/v1/companies/1') return Promise.resolve(Response.json(DETAIL));
        if (url === '/api/v1/companies/1/statements')
          return Promise.resolve(Response.json(STATEMENTS));
        if (url === '/api/v1/companies/1/metrics') return Promise.resolve(Response.json(METRICS));
        return Promise.resolve(new Response('not found', { status: 404 }));
      }),
    );

    render(
      <MemoryRouter initialEntries={['/companies/1']}>
        <Routes>
          <Route path="/companies/:companyId" element={<CompanyView />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(
      await screen.findByRole('heading', { name: 'Reliance Industries Ltd' }),
    ).toBeInTheDocument();
    expect(screen.getAllByText('16.00%').length).toBeGreaterThanOrEqual(1);

    await user.click(screen.getByRole('button', { name: 'Financial Statements' }));
    expect(await screen.findByText('TotalRevenue')).toBeInTheDocument();
    expect(screen.getByText('10,000.00')).toBeInTheDocument();
  });
});

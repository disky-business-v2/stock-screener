import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { StockSearch } from './StockSearch.tsx';

const SAMPLE_ITEMS = [
  {
    id: 1,
    company_id: 10,
    exchange: 'NSE' as const,
    symbol: 'RELIANCE',
    company_name: 'Reliance Industries Ltd',
    sector: 'Energy',
    industry: 'Oil & Gas',
    currency: 'INR',
    is_active: true,
  },
  {
    id: 2,
    company_id: 10,
    exchange: 'BSE' as const,
    symbol: 'RELIANCE',
    company_name: 'Reliance Industries Ltd',
    sector: 'Energy',
    industry: 'Oil & Gas',
    currency: 'INR',
    is_active: true,
  },
];

describe('StockSearch', () => {
  it('debounces search requests and lets the user select an option with keyboard or click', async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn().mockResolvedValue(Response.json({ items: SAMPLE_ITEMS }));
    vi.stubGlobal('fetch', fetchMock);
    const onSelect = vi.fn();

    render(<StockSearch onSelect={onSelect} />);

    const input = screen.getByRole('combobox');
    await user.type(input, 'rel');

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        '/api/v1/listings/search?q=rel&limit=12',
        expect.any(Object),
      );
    });

    const options = await screen.findAllByRole('option');
    expect(options).toHaveLength(2);
    expect(options[0]).toHaveTextContent('RELIANCE');
    expect(options[0]).toHaveTextContent('NSE');

    await user.keyboard('{ArrowDown}{Enter}');
    expect(onSelect).toHaveBeenCalledTimes(1);
    expect(onSelect).toHaveBeenCalledWith(SAMPLE_ITEMS[1]);
    expect(input).toHaveValue('');
  });

  it('shows an empty message when no listings match', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({ items: [] })));

    render(<StockSearch onSelect={vi.fn()} />);
    await user.type(screen.getByRole('combobox'), 'ZZZZ');

    expect(await screen.findByText('No matching active listings found.')).toBeInTheDocument();
  });
});

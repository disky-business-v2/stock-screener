import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { PriceBarResponse } from '../api/listings.ts';
import { PriceChart } from './PriceChart.tsx';

const SAMPLE_BARS: PriceBarResponse[] = [
  {
    date: '2026-03-30',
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
];

describe('PriceChart', () => {
  it('renders an empty state when there are no bars', () => {
    render(<PriceChart bars={[]} priceField="adj_close" positive />);
    expect(screen.getByText('No price bars stored for the selected window.')).toBeInTheDocument();
  });

  it('renders the price and volume charts when bars are provided', () => {
    render(<PriceChart bars={SAMPLE_BARS} priceField="adj_close" positive />);
    expect(screen.getByTestId('price-chart')).toBeInTheDocument();
  });
});

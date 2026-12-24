import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeAll, describe, expect, it, vi } from 'vitest';
import { StockChartView } from './StockChartView.tsx';

beforeAll(async () => {
  await Promise.all([import('./PriceChart.tsx'), import('./TechnicalAnalysisPanel.tsx')]);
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

  it('switches to Technicals tab and loads technical indicators', async () => {
    const user = userEvent.setup();
    const pricesPayload = makePricesPayload();
    const fetchMock = vi.fn((url: string) => {
      if (url.includes('/corporate-actions')) {
        return Promise.resolve(
          Response.json({
            listing: pricesPayload.listing,
            actions: [],
          }),
        );
      }
      if (url.includes('/technicals')) {
        return Promise.resolve(
          Response.json({
            listing: pricesPayload.listing,
            coverage: pricesPayload.coverage,
            range: pricesPayload.range,
            price_basis: 'adj_close',
            summary: {
              latest_price: 1470,
              latest_date: '2026-03-31',
              trend_regime: 'bullish',
              golden_cross: true,
              supertrend_signal: 'bullish',
              rsi_14: 61.5,
              weekly_rsi_14: 59.0,
              macd: 8.2,
              macd_signal: 6.1,
              macd_hist: 2.1,
              adx_14: 26.0,
              plus_di_14: 24.0,
              minus_di_14: 14.0,
              atr_14: 20.0,
              atr_pct: 0.0136,
              volume: 12000,
              volume_sma_20: 10000,
              relative_volume: 1.2,
              obv_trend: 'rising',
              cmf_20: 0.1,
              high_52w: 1500,
              low_52w: 1200,
              pct_from_52w_high: -0.02,
              pct_from_52w_low: 0.225,
              ath_price: 1500,
              ath_date: '2026-03-31',
              drawdown_from_ath_pct: -0.02,
              return_3m: 0.05,
              return_6m: 0.1,
              return_1y: 0.18,
              return_3y_cagr: null,
              annualized_volatility_1y: 0.19,
              moving_averages: [],
            },
            bars: pricesPayload.bars.map((b) => ({
              date: b.date,
              open: b.open,
              high: b.high,
              low: b.low,
              close: b.close,
              volume: b.volume,
              sma_20: 1410,
              sma_50: 1390,
              sma_100: 1350,
              sma_200: 1300,
              ema_20: 1415,
              ema_50: 1395,
              ema_200: 1310,
              bb_upper: 1480,
              bb_middle: 1410,
              bb_lower: 1340,
              bb_bandwidth: 0.1,
              supertrend: 1380,
              supertrend_direction: 1,
              rsi_14: 61.5,
              macd: 8.2,
              macd_signal: 6.1,
              macd_hist: 2.1,
              adx_14: 26.0,
              plus_di_14: 24.0,
              minus_di_14: 14.0,
              atr_14: 20.0,
              atr_pct: 0.0136,
              volume_sma_20: 10000,
              relative_volume: 1.2,
              obv: 21000,
              obv_sma_20: 18000,
              cmf_20: 0.1,
              drawdown_pct: -0.02,
            })),
          }),
        );
      }
      return Promise.resolve(Response.json(pricesPayload));
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={['/stocks/NSE/RELIANCE']}>
        <Routes>
          <Route path="/stocks/:exchange/:symbol" element={<StockChartView />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByTestId('price-chart')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Technicals' }));

    expect(await screen.findByTestId('technical-analysis-panel')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/listings/NSE/RELIANCE/technicals?period=1Y&interval=daily&price_basis=adj_close',
      expect.any(Object),
    );
    expect(screen.getByText('Golden Cross')).toBeInTheDocument();
  });

  it('requests adj_close technicals without a premature close fetch when opened directly on Technicals tab', async () => {
    const pricesPayload = makePricesPayload();
    const fetchMock = vi.fn((url: string) => {
      if (url.includes('/corporate-actions')) {
        return Promise.resolve(Response.json({ listing: pricesPayload.listing, actions: [] }));
      }
      if (url.includes('/technicals')) {
        return Promise.resolve(
          Response.json({
            listing: pricesPayload.listing,
            coverage: pricesPayload.coverage,
            range: pricesPayload.range,
            price_basis: 'adj_close',
            summary: {
              latest_price: 1470,
              latest_date: '2026-03-31',
              trend_regime: 'bullish',
              golden_cross: true,
              supertrend_signal: 'bullish',
              rsi_14: 61.5,
              weekly_rsi_14: 59.0,
              macd: 8.2,
              macd_signal: 6.1,
              macd_hist: 2.1,
              adx_14: 26.0,
              plus_di_14: 24.0,
              minus_di_14: 14.0,
              atr_14: 20.0,
              atr_pct: 0.0136,
              volume: 12000,
              volume_sma_20: 10000,
              relative_volume: 1.2,
              obv_trend: 'rising',
              cmf_20: 0.1,
              high_52w: 1500,
              low_52w: 1200,
              pct_from_52w_high: -0.02,
              pct_from_52w_low: 0.225,
              ath_price: 1500,
              ath_date: '2026-03-31',
              drawdown_from_ath_pct: -0.02,
              return_3m: 0.05,
              return_6m: 0.1,
              return_1y: 0.18,
              return_3y_cagr: null,
              annualized_volatility_1y: 0.19,
              moving_averages: [],
            },
            bars: pricesPayload.bars.map((b) => ({
              date: b.date,
              open: b.open,
              high: b.high,
              low: b.low,
              close: b.close,
              volume: b.volume,
              sma_20: null,
              sma_50: null,
              sma_100: null,
              sma_200: null,
              ema_20: null,
              ema_50: null,
              ema_200: null,
              bb_upper: null,
              bb_middle: null,
              bb_lower: null,
              bb_bandwidth: null,
              supertrend: null,
              supertrend_direction: null,
              rsi_14: null,
              macd: null,
              macd_signal: null,
              macd_hist: null,
              adx_14: null,
              plus_di_14: null,
              minus_di_14: null,
              atr_14: null,
              atr_pct: null,
              volume_sma_20: null,
              relative_volume: null,
              obv: null,
              obv_sma_20: null,
              cmf_20: null,
              drawdown_pct: null,
            })),
          }),
        );
      }
      return Promise.resolve(Response.json(pricesPayload));
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={['/stocks/NSE/RELIANCE?tab=technicals']}>
        <Routes>
          <Route path="/stocks/:exchange/:symbol" element={<StockChartView />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByTestId('technical-analysis-panel')).toBeInTheDocument();
    const techUrls = fetchMock.mock.calls
      .map(([u]) => String(u))
      .filter((u) => u.includes('/technicals'));
    expect(techUrls).toEqual([
      '/api/v1/listings/NSE/RELIANCE/technicals?period=1Y&interval=daily&price_basis=adj_close',
    ]);
  });

  it('explains insufficient history when 50 MA / 200 MA cannot be plotted on short BSE history', async () => {
    const user = userEvent.setup();
    const shortPrices = makePricesPayload({
      listing: {
        id: 3,
        company_id: 10,
        exchange: 'BSE',
        symbol: 'RELIANCE',
        company_name: 'Reliance Industries Ltd',
        currency: 'INR',
        is_active: true,
      },
      coverage: {
        first_date: '2026-11-13',
        last_date: '2026-12-24',
        bar_count: 28,
        last_fetched_at: '2026-12-24T07:28:59Z',
        adjusted_through: '2026-06-05',
        needs_backfill: false,
      },
      range: {
        period: 'MAX',
        interval: 'daily',
        requested_start: '2026-11-13',
        requested_end: '2026-12-24',
        effective_start: '2026-11-13',
        effective_end: '2026-12-24',
        truncated: false,
      },
    });
    const fetchMock = vi.fn((url: string) => {
      if (url.includes('/corporate-actions')) {
        return Promise.resolve(Response.json({ listing: shortPrices.listing, actions: [] }));
      }
      if (url.includes('/technicals')) {
        return Promise.resolve(
          Response.json({
            listing: shortPrices.listing,
            coverage: shortPrices.coverage,
            range: shortPrices.range,
            price_basis: 'adj_close',
            summary: {
              latest_price: 1224,
              latest_date: '2026-12-24',
              trend_regime: 'bearish',
              golden_cross: null,
              supertrend_signal: 'bearish',
              rsi_14: 23.8,
              weekly_rsi_14: null,
              macd: null,
              macd_signal: null,
              macd_hist: null,
              adx_14: null,
              plus_di_14: null,
              minus_di_14: null,
              atr_14: 20,
              atr_pct: 0.016,
              volume: 300000,
              volume_sma_20: 400000,
              relative_volume: 0.75,
              obv_trend: 'falling',
              cmf_20: -0.1,
              high_52w: 1400,
              low_52w: 1220,
              pct_from_52w_high: -0.12,
              pct_from_52w_low: 0.003,
              ath_price: 1400,
              ath_date: '2026-11-25',
              drawdown_from_ath_pct: -0.12,
              return_3m: null,
              return_6m: null,
              return_1y: null,
              return_3y_cagr: null,
              annualized_volatility_1y: null,
              moving_averages: [],
            },
            bars: shortPrices.bars.map((b) => ({
              date: b.date,
              open: b.open,
              high: b.high,
              low: b.low,
              close: b.close,
              volume: b.volume,
              sma_20: 1280,
              sma_50: null,
              sma_100: null,
              sma_200: null,
              ema_20: 1275,
              ema_50: null,
              ema_200: null,
              bb_upper: 1350,
              bb_middle: 1280,
              bb_lower: 1210,
              bb_bandwidth: 0.1,
              supertrend: 1300,
              supertrend_direction: -1,
              rsi_14: 23.8,
              macd: null,
              macd_signal: null,
              macd_hist: null,
              adx_14: null,
              plus_di_14: null,
              minus_di_14: null,
              atr_14: 20,
              atr_pct: 0.016,
              volume_sma_20: 400000,
              relative_volume: 0.75,
              obv: -500000,
              obv_sma_20: -200000,
              cmf_20: -0.1,
              drawdown_pct: -0.12,
            })),
          }),
        );
      }
      return Promise.resolve(Response.json(shortPrices));
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={['/stocks/BSE/RELIANCE?period=MAX']}>
        <Routes>
          <Route path="/stocks/:exchange/:symbol" element={<StockChartView />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByTestId('price-chart')).toBeInTheDocument();
    expect(screen.getByText(/Only 28 stored daily bars for BSE:RELIANCE/i)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '50 MA' }));
    await user.click(screen.getByRole('button', { name: '200 MA' }));

    expect(
      await screen.findByText(/Not enough price history to plot: 50 MA \(needs 50\+ bars\), 200 MA \(needs 200\+ bars\)/i),
    ).toBeInTheDocument();
  });
});

import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import type { ListingTechnicalsResponse } from '../api/listings.ts';
import { TechnicalAnalysisPanel } from './TechnicalAnalysisPanel.tsx';

function makeTechnicalsPayload(
  overrides: Partial<ListingTechnicalsResponse> = {},
): ListingTechnicalsResponse {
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
      first_date: '2024-01-01',
      last_date: '2026-03-31',
      bar_count: 520,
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
    price_basis: 'adj_close',
    summary: {
      latest_price: 1470,
      latest_date: '2026-03-31',
      trend_regime: 'bullish',
      golden_cross: true,
      supertrend_signal: 'bullish',
      rsi_14: 62.4,
      weekly_rsi_14: 58.1,
      macd: 12.5,
      macd_signal: 9.2,
      macd_hist: 3.3,
      adx_14: 28.4,
      plus_di_14: 26.1,
      minus_di_14: 14.2,
      atr_14: 24.5,
      atr_pct: 0.0167,
      volume: 1500000,
      volume_sma_20: 1000000,
      relative_volume: 1.5,
      obv_trend: 'rising',
      cmf_20: 0.14,
      high_52w: 1520,
      low_52w: 1180,
      pct_from_52w_high: -0.0329,
      pct_from_52w_low: 0.2458,
      ath_price: 1600,
      ath_date: '2024-09-10',
      drawdown_from_ath_pct: -0.08125,
      return_3m: 0.085,
      return_6m: 0.142,
      return_1y: 0.215,
      return_3y_cagr: 0.168,
      annualized_volatility_1y: 0.224,
      moving_averages: [
        {
          key: 'sma_50',
          label: '50 SMA',
          kind: 'SMA',
          period: 50,
          value: 1410,
          pct_diff: 0.0426,
          slope: 'rising',
          position: 'above',
        },
        {
          key: 'sma_200',
          label: '200 SMA',
          kind: 'SMA',
          period: 200,
          value: 1320,
          pct_diff: 0.1136,
          slope: 'rising',
          position: 'above',
        },
      ],
    },
    bars: [
      {
        date: '2026-03-30',
        open: 1390,
        high: 1410,
        low: 1380,
        close: 1400,
        volume: 900000,
        sma_20: 1385,
        sma_50: 1395,
        sma_100: 1350,
        sma_200: 1315,
        ema_20: 1390,
        ema_50: 1398,
        ema_200: 1322,
        bb_upper: 1430,
        bb_middle: 1385,
        bb_lower: 1340,
        bb_bandwidth: 0.065,
        supertrend: 1360,
        supertrend_direction: 1,
        rsi_14: 58.2,
        macd: 10.1,
        macd_signal: 8.5,
        macd_hist: 1.6,
        adx_14: 27.1,
        plus_di_14: 25.0,
        minus_di_14: 15.0,
        atr_14: 23.0,
        atr_pct: 0.0164,
        volume_sma_20: 950000,
        relative_volume: 0.95,
        obv: 5000000,
        obv_sma_20: 4800000,
        cmf_20: 0.11,
        drawdown_pct: -0.125,
      },
      {
        date: '2026-03-31',
        open: 1405,
        high: 1480,
        low: 1400,
        close: 1470,
        volume: 1500000,
        sma_20: 1395,
        sma_50: 1410,
        sma_100: 1355,
        sma_200: 1320,
        ema_20: 1400,
        ema_50: 1404,
        ema_200: 1325,
        bb_upper: 1445,
        bb_middle: 1395,
        bb_lower: 1345,
        bb_bandwidth: 0.072,
        supertrend: 1375,
        supertrend_direction: 1,
        rsi_14: 62.4,
        macd: 12.5,
        macd_signal: 9.2,
        macd_hist: 3.3,
        adx_14: 28.4,
        plus_di_14: 26.1,
        minus_di_14: 14.2,
        atr_14: 24.5,
        atr_pct: 0.0167,
        volume_sma_20: 1000000,
        relative_volume: 1.5,
        obv: 6500000,
        obv_sma_20: 4950000,
        cmf_20: 0.14,
        drawdown_pct: -0.08125,
      },
    ],
    ...overrides,
  };
}

describe('TechnicalAnalysisPanel', () => {
  it('renders summary cards, moving average table, and sub-chart mode switch', async () => {
    const user = userEvent.setup();
    render(<TechnicalAnalysisPanel data={makeTechnicalsPayload()} />);

    expect(screen.getByTestId('technical-analysis-panel')).toBeInTheDocument();
    expect(screen.getByText('Bullish')).toBeInTheDocument();
    expect(screen.getByText('Golden Cross')).toBeInTheDocument();
    expect(screen.getByText('62.4 / 58.1')).toBeInTheDocument();
    expect(screen.getByText('1.50x avg vol')).toBeInTheDocument();
    expect(screen.getByText('50 SMA')).toBeInTheDocument();
    expect(screen.getByText('200 SMA')).toBeInTheDocument();
    expect(screen.getByTestId('technical-volume-chart')).toBeInTheDocument();
    expect(screen.getByText('Volume & 20 SMA')).toBeInTheDocument();
    expect(screen.getByText('RSI (14)')).toBeInTheDocument();
    expect(screen.getByText('MACD (12, 26, 9)')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'ADX & Drawdown' }));
    expect(screen.getByText('ADX (14) & DI+ / DI-')).toBeInTheDocument();
    expect(screen.getByText('Drawdown from Peak (%)')).toBeInTheDocument();
  });

  it('renders an empty state when no bars are present', () => {
    render(<TechnicalAnalysisPanel data={makeTechnicalsPayload({ bars: [] })} />);
    expect(
      screen.getByText('No price bars stored to compute technical indicators.'),
    ).toBeInTheDocument();
  });
});

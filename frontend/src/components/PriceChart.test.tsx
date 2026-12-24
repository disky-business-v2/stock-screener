import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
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

  it('renders overlays and oscillators into SVG', () => {
    const cwSpy = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(800);
    const chSpy = vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(320);

    try {
      const bars: PriceBarResponse[] = Array.from({ length: 10 }, (_, idx) => ({
        date: `2026-03-${String(10 + idx).padStart(2, '0')}`,
        open: 1380 + idx * 10,
        high: 1410 + idx * 10,
        low: 1370 + idx * 10,
        close: 1400 + idx * 10,
        adj_close: 1400 + idx * 10,
        volume: 9000 + idx * 500,
      }));
      const technicalBars = bars.map((b, idx) => ({
        date: b.date,
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
        volume: b.volume,
        sma_20: 1385 + idx * 10,
        sma_50: idx >= 3 ? 1370 + idx * 10 : null,
        sma_100: null,
        sma_200: idx >= 5 ? 1320 + idx * 10 : null,
        ema_20: 1390 + idx * 10,
        ema_50: 1375 + idx * 10,
        ema_200: 1325 + idx * 10,
        bb_upper: 1450 + idx * 10,
        bb_middle: 1390 + idx * 10,
        bb_lower: 1330 + idx * 10,
        bb_bandwidth: 0.08,
        supertrend: 1360,
        supertrend_direction: 1,
        rsi_14: 55 + idx,
        macd: 4.5 + idx,
        macd_signal: 3.2 + idx,
        macd_hist: idx % 2 === 0 ? 1.3 : -0.8,
        adx_14: 25,
        plus_di_14: 22,
        minus_di_14: 15,
        atr_14: 20,
        atr_pct: 0.014,
        volume_sma_20: 10000,
        relative_volume: 1.1,
        obv: 10000,
        obv_sma_20: 9500,
        cmf_20: 0.1,
        drawdown_pct: -0.02,
      }));

      const { container, rerender } = render(
        <PriceChart
          bars={bars}
          priceField="adj_close"
          positive
          technicalBars={technicalBars}
          overlays={{ sma50: true, sma200: true, bollinger: true, oscillator: 'rsi' }}
        />,
      );
      const curvesRsi = Array.from(container.querySelectorAll('.recharts-line-curve')).map((el) =>
        el.getAttribute('d'),
      );
      expect(curvesRsi.filter(Boolean).length).toBe(5);

      rerender(
        <PriceChart
          bars={bars}
          priceField="adj_close"
          positive
          technicalBars={technicalBars}
          overlays={{ sma50: true, sma200: false, bollinger: false, oscillator: 'macd' }}
        />,
      );
      const curvesMacd = Array.from(container.querySelectorAll('.recharts-line-curve')).map((el) =>
        el.getAttribute('d'),
      );
      expect(curvesMacd.filter(Boolean).length).toBe(3);
      expect(screen.getByTestId('macd-oscillator-chart')).toBeInTheDocument();

      const nullOscillatorBars = technicalBars.map((tb) => ({
        ...tb,
        rsi_14: null,
        macd: null,
        macd_signal: null,
        macd_hist: null,
      }));
      rerender(
        <PriceChart
          bars={bars}
          priceField="adj_close"
          positive
          technicalBars={nullOscillatorBars}
          overlays={{ sma50: false, sma200: false, bollinger: false, oscillator: 'rsi' }}
        />,
      );
      expect(screen.queryByTestId('rsi-oscillator-chart')).not.toBeInTheDocument();
    } finally {
      cwSpy.mockRestore();
      chSpy.mockRestore();
    }
  });
});

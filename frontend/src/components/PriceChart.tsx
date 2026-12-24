import { useMemo } from 'react';
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { PriceBarResponse, TechnicalBarResponse } from '../api/listings.ts';
import {
  formatChartAxisDate,
  formatDate,
  formatIndianCompact,
  formatInr,
} from '../utils/format.ts';

export type PriceField = 'adj_close' | 'close';

export interface PriceOverlayConfig {
  sma50: boolean;
  sma200: boolean;
  bollinger: boolean;
  oscillator: 'none' | 'rsi' | 'macd';
}

interface PriceChartProps {
  bars: PriceBarResponse[];
  priceField: PriceField;
  positive: boolean;
  technicalBars?: TechnicalBarResponse[];
  overlays?: PriceOverlayConfig;
}

type MergedChartBar = PriceBarResponse & {
  sma_50?: number | null;
  sma_200?: number | null;
  bb_upper?: number | null;
  bb_lower?: number | null;
  rsi_14?: number | null;
  macd?: number | null;
  macd_signal?: number | null;
  macd_hist?: number | null;
};

interface PriceTooltipProps {
  active?: boolean;
  payload?: readonly { payload?: MergedChartBar }[];
  priceField: PriceField;
}

function daysBetween(firstIso: string, lastIso: string): number {
  const first = Date.parse(`${firstIso}T00:00:00Z`);
  const last = Date.parse(`${lastIso}T00:00:00Z`);
  if (Number.isNaN(first) || Number.isNaN(last)) return 0;
  return Math.max(0, Math.round((last - first) / 86_400_000));
}

function PriceTooltip({ active, payload, priceField }: PriceTooltipProps) {
  if (!active || !payload || payload.length === 0) return null;
  const bar = payload[0]?.payload;
  if (!bar) return null;

  return (
    <div className="rounded-lg border border-stone-200 bg-white/95 px-3 py-2 text-xs shadow-md backdrop-blur-xs">
      <p className="mb-1.5 font-medium text-stone-900">{formatDate(bar.date)}</p>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-0.5 tabular-nums">
        <dt className="text-stone-500">{priceField === 'adj_close' ? 'Adj Close' : 'Close'}</dt>
        <dd className="text-right font-semibold text-stone-900">{formatInr(bar[priceField])}</dd>
        {priceField === 'adj_close' && (
          <>
            <dt className="text-stone-500">Close</dt>
            <dd className="text-right text-stone-700">{formatInr(bar.close)}</dd>
          </>
        )}
        <dt className="text-stone-500">Open</dt>
        <dd className="text-right text-stone-700">{formatInr(bar.open)}</dd>
        <dt className="text-stone-500">High</dt>
        <dd className="text-right text-stone-700">{formatInr(bar.high)}</dd>
        <dt className="text-stone-500">Low</dt>
        <dd className="text-right text-stone-700">{formatInr(bar.low)}</dd>
        <dt className="text-stone-500">Volume</dt>
        <dd className="text-right text-stone-700">{formatIndianCompact(bar.volume)}</dd>
        {bar.sma_50 !== undefined && bar.sma_50 !== null && (
          <>
            <dt className="text-amber-700">50 MA</dt>
            <dd className="text-right text-stone-700">{formatInr(bar.sma_50)}</dd>
          </>
        )}
        {bar.sma_200 !== undefined && bar.sma_200 !== null && (
          <>
            <dt className="text-indigo-700">200 MA</dt>
            <dd className="text-right text-stone-700">{formatInr(bar.sma_200)}</dd>
          </>
        )}
        {bar.bb_upper !== undefined && bar.bb_upper !== null && bar.bb_lower !== null && (
          <>
            <dt className="text-stone-500">Bollinger</dt>
            <dd className="text-right text-stone-700">
              {formatInr(bar.bb_lower)} – {formatInr(bar.bb_upper)}
            </dd>
          </>
        )}
      </dl>
    </div>
  );
}

/** Responsive price area chart paired with a synchronized volume bar chart and optional overlays. */
export function PriceChart({
  bars,
  priceField,
  positive,
  technicalBars,
  overlays,
}: PriceChartProps) {
  const mergedBars = useMemo<MergedChartBar[]>(() => {
    if (!technicalBars || technicalBars.length === 0) return bars;
    const byDate = new Map(technicalBars.map((tb) => [tb.date, tb]));
    return bars.map((bar) => {
      const tech = byDate.get(bar.date);
      if (!tech) return bar;
      return {
        ...bar,
        sma_50: tech.sma_50,
        sma_200: tech.sma_200,
        bb_upper: tech.bb_upper,
        bb_lower: tech.bb_lower,
        rsi_14: tech.rsi_14,
        macd: tech.macd,
        macd_signal: tech.macd_signal,
        macd_hist: tech.macd_hist,
      };
    });
  }, [bars, technicalBars]);

  const firstBar = bars[0];
  const lastBar = bars[bars.length - 1];
  if (!firstBar || !lastBar) {
    return (
      <div className="flex h-80 items-center justify-center rounded-lg border border-dashed border-stone-200 bg-stone-50/50 text-sm text-stone-500">
        No price bars stored for the selected window.
      </div>
    );
  }

  const stroke = positive ? '#059669' : '#e11d48';
  const fillId = positive ? 'priceFillPositive' : 'priceFillNegative';
  const spanDays = daysBetween(firstBar.date, lastBar.date);
  const hasVolume = bars.some((bar) => bar.volume !== null && bar.volume > 0);
  const oscillator = overlays?.oscillator ?? 'none';
  const hasRsiData = mergedBars.some((b) => b.rsi_14 !== undefined && b.rsi_14 !== null);
  const hasMacdData = mergedBars.some(
    (b) =>
      (b.macd !== undefined && b.macd !== null) ||
      (b.macd_signal !== undefined && b.macd_signal !== null) ||
      (b.macd_hist !== undefined && b.macd_hist !== null),
  );
  const showOscillator =
    (oscillator === 'rsi' && hasRsiData) || (oscillator === 'macd' && hasMacdData);

  return (
    <div data-testid="price-chart" className="space-y-2">
      <div className="h-80 w-full">
        <ResponsiveContainer
          width="100%"
          height="100%"
          initialDimension={{ width: 800, height: 320 }}
        >
          <ComposedChart
            data={mergedBars}
            syncId="stock-price"
            margin={{ top: 8, right: 8, left: 4, bottom: 0 }}
          >
            <defs>
              <linearGradient id={fillId} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={stroke} stopOpacity={0.18} />
                <stop offset="100%" stopColor={stroke} stopOpacity={0.01} />
              </linearGradient>
            </defs>
            <CartesianGrid stroke="#e7e5e4" strokeDasharray="3 3" vertical={false} />
            <XAxis
              dataKey="date"
              tickFormatter={(value: string) => formatChartAxisDate(value, spanDays)}
              tick={{ fontSize: 11, fill: '#78716c' }}
              tickLine={false}
              axisLine={{ stroke: '#e7e5e4' }}
              minTickGap={36}
              hide={hasVolume || showOscillator}
            />
            <YAxis
              domain={['auto', 'auto']}
              orientation="right"
              tickFormatter={(value: number) => formatInr(value, { decimals: 0 })}
              tick={{ fontSize: 11, fill: '#78716c' }}
              tickLine={false}
              axisLine={false}
              width={74}
            />
            <Tooltip
              content={({ active, payload }) => (
                <PriceTooltip active={active} payload={payload} priceField={priceField} />
              )}
            />
            {overlays?.bollinger && (
              <>
                <Line
                  type="monotone"
                  dataKey="bb_upper"
                  stroke="#a8a29e"
                  strokeDasharray="4 3"
                  dot={false}
                  strokeWidth={1.2}
                  isAnimationActive={false}
                />
                <Line
                  type="monotone"
                  dataKey="bb_lower"
                  stroke="#a8a29e"
                  strokeDasharray="4 3"
                  dot={false}
                  strokeWidth={1.2}
                  isAnimationActive={false}
                />
              </>
            )}
            <Area
              type="monotone"
              dataKey={priceField}
              stroke={stroke}
              strokeWidth={2}
              fill={`url(#${fillId})`}
              connectNulls={false}
              isAnimationActive={false}
              activeDot={{ r: 4, strokeWidth: 0, fill: stroke }}
            />
            {overlays?.sma50 && (
              <Line
                type="monotone"
                dataKey="sma_50"
                stroke="#d97706"
                dot={false}
                strokeWidth={1.5}
                isAnimationActive={false}
              />
            )}
            {overlays?.sma200 && (
              <Line
                type="monotone"
                dataKey="sma_200"
                stroke="#4f46e5"
                dot={false}
                strokeWidth={1.6}
                isAnimationActive={false}
              />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      {hasVolume && (
        <div className="h-24 w-full">
          <ResponsiveContainer
            width="100%"
            height="100%"
            initialDimension={{ width: 800, height: 96 }}
          >
            <BarChart
              data={mergedBars}
              syncId="stock-price"
              margin={{ top: 0, right: 8, left: 4, bottom: 0 }}
            >
              <XAxis
                dataKey="date"
                tickFormatter={(value: string) => formatChartAxisDate(value, spanDays)}
                tick={{ fontSize: 11, fill: '#78716c' }}
                tickLine={false}
                axisLine={{ stroke: '#e7e5e4' }}
                minTickGap={36}
                hide={showOscillator}
              />
              <YAxis
                orientation="right"
                tickFormatter={(value: number) => formatIndianCompact(value)}
                tick={{ fontSize: 10, fill: '#a8a29e' }}
                tickLine={false}
                axisLine={false}
                width={74}
                tickCount={3}
              />
              <Tooltip content={() => null} />
              <Bar dataKey="volume" fill="#d6d3d1" isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {showOscillator && oscillator === 'rsi' && (
        <div data-testid="rsi-oscillator-chart" className="h-28 w-full">
          <ResponsiveContainer
            width="100%"
            height="100%"
            initialDimension={{ width: 800, height: 112 }}
          >
            <LineChart
              data={mergedBars}
              syncId="stock-price"
              margin={{ top: 4, right: 8, left: 4, bottom: 0 }}
            >
              <CartesianGrid stroke="#e7e5e4" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="date"
                tickFormatter={(value: string) => formatChartAxisDate(value, spanDays)}
                tick={{ fontSize: 11, fill: '#78716c' }}
                tickLine={false}
                axisLine={{ stroke: '#e7e5e4' }}
                minTickGap={36}
              />
              <YAxis
                domain={[0, 100]}
                ticks={[30, 50, 70]}
                orientation="right"
                tick={{ fontSize: 10, fill: '#78716c' }}
                tickLine={false}
                axisLine={false}
                width={74}
              />
              <Tooltip
                formatter={(val: unknown) => [
                  typeof val === 'number' ? val.toFixed(1) : '—',
                  'RSI (14)',
                ]}
                labelFormatter={(label: unknown) => formatDate(String(label))}
              />
              <ReferenceLine y={70} stroke="#e11d48" strokeDasharray="3 3" />
              <ReferenceLine y={30} stroke="#059669" strokeDasharray="3 3" />
              <Line
                type="monotone"
                dataKey="rsi_14"
                stroke="#2563eb"
                dot={false}
                strokeWidth={1.5}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {showOscillator && oscillator === 'macd' && (
        <div data-testid="macd-oscillator-chart" className="h-28 w-full">
          <ResponsiveContainer
            width="100%"
            height="100%"
            initialDimension={{ width: 800, height: 112 }}
          >
            <ComposedChart
              data={mergedBars}
              syncId="stock-price"
              margin={{ top: 4, right: 8, left: 4, bottom: 0 }}
            >
              <CartesianGrid stroke="#e7e5e4" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="date"
                tickFormatter={(value: string) => formatChartAxisDate(value, spanDays)}
                tick={{ fontSize: 11, fill: '#78716c' }}
                tickLine={false}
                axisLine={{ stroke: '#e7e5e4' }}
                minTickGap={36}
              />
              <YAxis
                orientation="right"
                tick={{ fontSize: 10, fill: '#78716c' }}
                tickLine={false}
                axisLine={false}
                width={74}
                tickCount={3}
              />
              <Tooltip
                formatter={(val: unknown, name: unknown) => [
                  typeof val === 'number' ? val.toFixed(2) : '—',
                  String(name),
                ]}
                labelFormatter={(label: unknown) => formatDate(String(label))}
              />
              <ReferenceLine y={0} stroke="#a8a29e" />
              <Bar dataKey="macd_hist" name="Histogram" isAnimationActive={false}>
                {mergedBars.map((entry) => (
                  <Cell
                    key={entry.date}
                    fill={
                      entry.macd_hist !== undefined &&
                      entry.macd_hist !== null &&
                      entry.macd_hist >= 0
                        ? '#10b981'
                        : '#f43f5e'
                    }
                    fillOpacity={0.65}
                  />
                ))}
              </Bar>
              <Line
                type="monotone"
                dataKey="macd"
                name="MACD"
                stroke="#1c1917"
                dot={false}
                strokeWidth={1.4}
                isAnimationActive={false}
              />
              <Line
                type="monotone"
                dataKey="macd_signal"
                name="Signal"
                stroke="#d97706"
                dot={false}
                strokeWidth={1.4}
                isAnimationActive={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}

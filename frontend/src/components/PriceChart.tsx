import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { PriceBarResponse } from '../api/listings.ts';
import {
  formatChartAxisDate,
  formatDate,
  formatIndianCompact,
  formatInr,
} from '../utils/format.ts';

export type PriceField = 'adj_close' | 'close';

interface PriceChartProps {
  bars: PriceBarResponse[];
  priceField: PriceField;
  positive: boolean;
}

interface PriceTooltipProps {
  active?: boolean;
  payload?: readonly { payload?: PriceBarResponse }[];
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
      </dl>
    </div>
  );
}

/** Responsive price area chart paired with a synchronized volume bar chart. */
export function PriceChart({ bars, priceField, positive }: PriceChartProps) {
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

  return (
    <div data-testid="price-chart" className="space-y-2">
      <div className="h-80 w-full">
        <ResponsiveContainer
          width="100%"
          height="100%"
          initialDimension={{ width: 800, height: 320 }}
        >
          <AreaChart
            data={bars}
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
              hide={hasVolume}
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
          </AreaChart>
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
              data={bars}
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
    </div>
  );
}

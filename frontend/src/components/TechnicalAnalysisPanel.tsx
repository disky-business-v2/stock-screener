import { useMemo, useState } from 'react';
import {
  Area,
  Bar,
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
import type {
  ListingTechnicalsResponse,
  MovingAverageStatusResponse,
  TechnicalBarResponse,
} from '../api/listings.ts';
import {
  formatChartAxisDate,
  formatDate,
  formatIndianCompact,
  formatInr,
  formatPercent,
  formatSignedPercent,
} from '../utils/format.ts';

interface TechnicalAnalysisPanelProps {
  data: ListingTechnicalsResponse;
}

type SubChartMode = 'momentum' | 'volatility';

function daysBetween(firstIso: string, lastIso: string): number {
  const first = Date.parse(`${firstIso}T00:00:00Z`);
  const last = Date.parse(`${lastIso}T00:00:00Z`);
  if (Number.isNaN(first) || Number.isNaN(last)) return 0;
  return Math.max(0, Math.round((last - first) / 86_400_000));
}

function regimeBadge(regime: string): { label: string; className: string } {
  switch (regime) {
    case 'bullish':
      return { label: 'Bullish', className: 'bg-emerald-50 text-emerald-700 border-emerald-200' };
    case 'bearish':
      return { label: 'Bearish', className: 'bg-rose-50 text-rose-700 border-rose-200' };
    case 'neutral':
      return { label: 'Neutral', className: 'bg-amber-50 text-amber-800 border-amber-200' };
    default:
      return {
        label: 'Insufficient data',
        className: 'bg-stone-100 text-stone-600 border-stone-200',
      };
  }
}

function signalTone(value: string | null): string {
  if (value === 'bullish' || value === 'rising' || value === 'above') return 'text-emerald-700';
  if (value === 'bearish' || value === 'falling' || value === 'below') return 'text-rose-700';
  return 'text-stone-700';
}

function formatNum(value: number | null | undefined, decimals = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return value.toFixed(decimals);
}

function rsiLabel(rsi: number | null): string {
  if (rsi === null) return '—';
  if (rsi >= 70) return 'Overbought';
  if (rsi <= 30) return 'Oversold';
  if (rsi >= 55) return 'Bullish zone';
  if (rsi <= 45) return 'Weak zone';
  return 'Neutral';
}

function rangeMarkerPercent(
  low: number | null,
  high: number | null,
  current: number | null,
): number | null {
  if (low === null || high === null || current === null || high <= low) return null;
  const pct = ((current - low) / (high - low)) * 100;
  return Math.max(0, Math.min(100, pct));
}

function TechPriceTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: readonly { payload?: TechnicalBarResponse }[];
}) {
  if (!active || !payload || payload.length === 0) return null;
  const bar = payload[0]?.payload;
  if (!bar) return null;

  return (
    <div className="rounded-lg border border-stone-200 bg-white/95 px-3 py-2 text-xs shadow-md backdrop-blur-xs">
      <p className="mb-1.5 font-medium text-stone-900">{formatDate(bar.date)}</p>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-0.5 tabular-nums">
        <dt className="text-stone-500">Price</dt>
        <dd className="text-right font-semibold text-stone-900">{formatInr(bar.close)}</dd>
        {bar.sma_50 !== null && (
          <>
            <dt className="text-amber-700">50 MA</dt>
            <dd className="text-right text-stone-700">{formatInr(bar.sma_50)}</dd>
          </>
        )}
        {bar.sma_200 !== null && (
          <>
            <dt className="text-indigo-700">200 MA</dt>
            <dd className="text-right text-stone-700">{formatInr(bar.sma_200)}</dd>
          </>
        )}
        {bar.supertrend !== null && (
          <>
            <dt className="text-stone-500">Supertrend</dt>
            <dd className="text-right text-stone-700">{formatInr(bar.supertrend)}</dd>
          </>
        )}
        <dt className="text-stone-500">RSI (14)</dt>
        <dd className="text-right text-stone-700">{formatNum(bar.rsi_14, 1)}</dd>
        <dt className="text-stone-500">Volume</dt>
        <dd className="text-right text-stone-700">{formatIndianCompact(bar.volume)}</dd>
      </dl>
    </div>
  );
}

function MovingAverageRow({ row }: { row: MovingAverageStatusResponse }) {
  return (
    <tr className="hover:bg-stone-50/70">
      <td className="px-5 py-2.5 font-medium text-stone-900">{row.label}</td>
      <td className="px-3 py-2.5 text-xs text-stone-500">{row.kind}</td>
      <td className="px-3 py-2.5 text-right tabular-nums text-stone-800">{formatInr(row.value)}</td>
      <td
        className={`px-3 py-2.5 text-right tabular-nums font-medium ${
          row.pct_diff === null
            ? 'text-stone-400'
            : row.pct_diff >= 0
              ? 'text-emerald-700'
              : 'text-rose-700'
        }`}
      >
        {formatSignedPercent(row.pct_diff)}
      </td>
      <td className={`px-3 py-2.5 capitalize ${signalTone(row.slope)}`}>{row.slope ?? '—'}</td>
      <td className="px-5 py-2.5 text-right">
        {row.position ? (
          <span
            className={`inline-flex rounded px-2 py-0.5 text-xs font-medium capitalize ${
              row.position === 'above'
                ? 'bg-emerald-50 text-emerald-700'
                : 'bg-rose-50 text-rose-700'
            }`}
          >
            {row.position}
          </span>
        ) : (
          <span className="text-stone-400">—</span>
        )}
      </td>
    </tr>
  );
}

/** Dedicated Technical Analyser tab content: summary cards, stacked indicator charts, and MA matrix. */
export function TechnicalAnalysisPanel({ data }: TechnicalAnalysisPanelProps) {
  const { summary, bars } = data;
  const [showSma50, setShowSma50] = useState(true);
  const [showSma200, setShowSma200] = useState(true);
  const [showBollinger, setShowBollinger] = useState(false);
  const [showSupertrend, setShowSupertrend] = useState(false);
  const [subChartMode, setSubChartMode] = useState<SubChartMode>('momentum');

  const chartData = useMemo(
    () =>
      bars.map((bar) => ({
        ...bar,
        drawdown_pct_100: bar.drawdown_pct !== null ? bar.drawdown_pct * 100 : null,
      })),
    [bars],
  );

  const firstBar = bars[0];
  const lastBar = bars[bars.length - 1];

  if (!firstBar || !lastBar) {
    return (
      <div className="flex h-64 items-center justify-center rounded-lg border border-dashed border-stone-200 bg-stone-50/50 text-sm text-stone-500">
        No price bars stored to compute technical indicators.
      </div>
    );
  }

  const spanDays = daysBetween(firstBar.date, lastBar.date);
  const hasVolume = bars.some((bar) => bar.volume !== null && bar.volume > 0);
  const hasVolumeSma = bars.some((bar) => bar.volume_sma_20 !== null);
  const regime = regimeBadge(summary.trend_regime);
  const markerPct = rangeMarkerPercent(summary.low_52w, summary.high_52w, summary.latest_price);
  const intervalUnit =
    data.range.interval === 'weekly' ? 'W' : data.range.interval === 'monthly' ? 'M' : 'D';

  return (
    <div data-testid="technical-analysis-panel" className="space-y-6">
      {/* 4 Summary Cards */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-stone-200 bg-stone-50/40 p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-stone-500">Trend Regime</span>
            <span
              className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${regime.className}`}
            >
              {regime.label}
            </span>
          </div>
          <dl className="mt-3 space-y-1.5 text-xs">
            <div className="flex items-center justify-between">
              <dt className="text-stone-500">50 / 200 Cross</dt>
              <dd className="font-medium text-stone-900">
                {summary.golden_cross === null
                  ? '—'
                  : summary.golden_cross
                    ? 'Golden Cross'
                    : 'Death Cross'}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-stone-500">Supertrend (10,3)</dt>
              <dd className={`font-medium capitalize ${signalTone(summary.supertrend_signal)}`}>
                {summary.supertrend_signal ?? '—'}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-stone-500">ADX (14{intervalUnit})</dt>
              <dd className="tabular-nums font-medium text-stone-900">
                {formatNum(summary.adx_14, 1)}
                {summary.adx_14 !== null && (
                  <span className="ml-1 text-stone-500">
                    ({summary.adx_14 >= 25 ? 'Trending' : 'Weak'})
                  </span>
                )}
              </dd>
            </div>
          </dl>
        </div>

        <div className="rounded-xl border border-stone-200 bg-stone-50/40 p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-stone-500">Momentum & Returns</span>
            <span className="text-[11px] text-stone-400">
              {rsiLabel(summary.weekly_rsi_14 ?? summary.rsi_14)}
            </span>
          </div>
          <dl className="mt-3 space-y-1.5 text-xs tabular-nums">
            <div className="flex items-center justify-between">
              <dt className="text-stone-500">RSI (14{intervalUnit}) / Weekly</dt>
              <dd className="font-medium text-stone-900">
                {formatNum(summary.rsi_14, 1)} / {formatNum(summary.weekly_rsi_14, 1)}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-stone-500">MACD Hist</dt>
              <dd
                className={`font-medium ${
                  summary.macd_hist === null
                    ? 'text-stone-400'
                    : summary.macd_hist >= 0
                      ? 'text-emerald-700'
                      : 'text-rose-700'
                }`}
              >
                {summary.macd_hist === null
                  ? '—'
                  : `${summary.macd_hist >= 0 ? '+' : ''}${summary.macd_hist.toFixed(2)}`}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-stone-500">1Y / 3Y CAGR</dt>
              <dd className="font-medium text-stone-900">
                {formatSignedPercent(summary.return_1y)} /{' '}
                {formatSignedPercent(summary.return_3y_cagr)}
              </dd>
            </div>
          </dl>
        </div>

        <div className="rounded-xl border border-stone-200 bg-stone-50/40 p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-stone-500">52W Range & ATH</span>
            <span className="text-[11px] tabular-nums text-rose-700">
              {summary.pct_from_52w_high !== null
                ? `${formatSignedPercent(summary.pct_from_52w_high)} off 52W H`
                : '—'}
            </span>
          </div>
          <div className="mt-3">
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-stone-200">
              <div
                className="h-full rounded-full bg-stone-800"
                style={{ width: `${markerPct ?? 0}%` }}
              />
            </div>
            <div className="mt-1 flex justify-between text-[11px] tabular-nums text-stone-500">
              <span>L {formatInr(summary.low_52w, { decimals: 0 })}</span>
              <span>H {formatInr(summary.high_52w, { decimals: 0 })}</span>
            </div>
          </div>
          <dl className="mt-2 space-y-1 text-xs tabular-nums">
            <div className="flex items-center justify-between">
              <dt className="text-stone-500">ATH Drawdown</dt>
              <dd className="font-medium text-rose-700">
                {formatSignedPercent(summary.drawdown_from_ath_pct)}
              </dd>
            </div>
          </dl>
        </div>

        <div className="rounded-xl border border-stone-200 bg-stone-50/40 p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-stone-500">Volume & Volatility</span>
            <span className="text-[11px] text-stone-400">
              {summary.relative_volume !== null
                ? `${summary.relative_volume.toFixed(2)}x avg vol`
                : '—'}
            </span>
          </div>
          <dl className="mt-3 space-y-1.5 text-xs tabular-nums">
            <div className="flex items-center justify-between">
              <dt className="text-stone-500">OBV Trend / CMF(20)</dt>
              <dd className="font-medium text-stone-900">
                <span className={`capitalize ${signalTone(summary.obv_trend)}`}>
                  {summary.obv_trend ?? '—'}
                </span>{' '}
                / {formatNum(summary.cmf_20, 2)}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-stone-500">ATR (14{intervalUnit})</dt>
              <dd className="font-medium text-stone-900">
                {formatInr(summary.atr_14)} ({formatPercent(summary.atr_pct)})
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-stone-500">1Y Volatility (Ann.)</dt>
              <dd className="font-medium text-stone-900">
                {formatPercent(summary.annualized_volatility_1y)}
              </dd>
            </div>
          </dl>
        </div>
      </div>

      {/* Overlay & Sub-chart controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-y border-stone-100 py-3">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="mr-1 text-xs font-medium text-stone-500">Overlays:</span>
          {[
            {
              label: `50 ${intervalUnit}MA`,
              active: showSma50,
              toggle: () => setShowSma50((v) => !v),
            },
            {
              label: `200 ${intervalUnit}MA`,
              active: showSma200,
              toggle: () => setShowSma200((v) => !v),
            },
            {
              label: 'Bollinger (20,2)',
              active: showBollinger,
              toggle: () => setShowBollinger((v) => !v),
            },
            {
              label: 'Supertrend (10,3)',
              active: showSupertrend,
              toggle: () => setShowSupertrend((v) => !v),
            },
          ].map((item) => (
            <button
              key={item.label}
              type="button"
              aria-pressed={item.active}
              onClick={item.toggle}
              className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                item.active
                  ? 'bg-stone-900 text-white'
                  : 'bg-stone-100 text-stone-600 hover:bg-stone-200 hover:text-stone-900'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div
          role="group"
          aria-label="Indicator sub-charts"
          className="inline-flex rounded-lg border border-stone-200 bg-stone-50 p-0.5"
        >
          <button
            type="button"
            aria-pressed={subChartMode === 'momentum'}
            onClick={() => setSubChartMode('momentum')}
            className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
              subChartMode === 'momentum'
                ? 'bg-white text-stone-900 shadow-xs'
                : 'text-stone-600 hover:text-stone-900'
            }`}
          >
            RSI & MACD
          </button>
          <button
            type="button"
            aria-pressed={subChartMode === 'volatility'}
            onClick={() => setSubChartMode('volatility')}
            className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
              subChartMode === 'volatility'
                ? 'bg-white text-stone-900 shadow-xs'
                : 'text-stone-600 hover:text-stone-900'
            }`}
          >
            ADX & Drawdown
          </button>
        </div>
      </div>

      {/* Stacked synchronized charts */}
      <div className="space-y-3">
        <div className="h-72 w-full">
          <ResponsiveContainer
            width="100%"
            height="100%"
            initialDimension={{ width: 800, height: 288 }}
          >
            <ComposedChart
              data={chartData}
              syncId="stock-technicals"
              margin={{ top: 8, right: 8, left: 4, bottom: 0 }}
            >
              <CartesianGrid stroke="#e7e5e4" strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="date" hide />
              <YAxis
                domain={['auto', 'auto']}
                orientation="right"
                tickFormatter={(v: number) => formatInr(v, { decimals: 0 })}
                tick={{ fontSize: 11, fill: '#78716c' }}
                tickLine={false}
                axisLine={false}
                width={74}
              />
              <Tooltip
                content={({ active, payload }) => (
                  <TechPriceTooltip active={active} payload={payload} />
                )}
              />
              {showBollinger && (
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
                dataKey="close"
                stroke="#1c1917"
                strokeWidth={1.8}
                fill="#e7e5e4"
                fillOpacity={0.35}
                connectNulls={false}
                isAnimationActive={false}
              />
              {showSma50 && (
                <Line
                  type="monotone"
                  dataKey="sma_50"
                  stroke="#d97706"
                  dot={false}
                  strokeWidth={1.5}
                  isAnimationActive={false}
                />
              )}
              {showSma200 && (
                <Line
                  type="monotone"
                  dataKey="sma_200"
                  stroke="#4f46e5"
                  dot={false}
                  strokeWidth={1.6}
                  isAnimationActive={false}
                />
              )}
              {showSupertrend && (
                <Line
                  type="stepAfter"
                  dataKey="supertrend"
                  stroke="#059669"
                  dot={false}
                  strokeWidth={1.4}
                  isAnimationActive={false}
                />
              )}
            </ComposedChart>
          </ResponsiveContainer>
        </div>

        {hasVolume && (
          <div data-testid="technical-volume-chart">
            <p className="mb-1 text-[11px] font-medium text-stone-500">
              {hasVolumeSma ? 'Volume & 20 SMA' : 'Volume'}
            </p>
            <div className="h-24 w-full">
              <ResponsiveContainer
                width="100%"
                height="100%"
                initialDimension={{ width: 800, height: 96 }}
              >
                <ComposedChart
                  data={chartData}
                  syncId="stock-technicals"
                  margin={{ top: 2, right: 8, left: 4, bottom: 0 }}
                >
                  <CartesianGrid stroke="#e7e5e4" strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="date" hide />
                  <YAxis
                    orientation="right"
                    tickFormatter={(v: number) => formatIndianCompact(v)}
                    tick={{ fontSize: 10, fill: '#a8a29e' }}
                    tickLine={false}
                    axisLine={false}
                    width={74}
                    tickCount={3}
                  />
                  <Tooltip content={() => null} />
                  <Bar dataKey="volume" fill="#d6d3d1" isAnimationActive={false} />
                  {hasVolumeSma && (
                    <Line
                      type="monotone"
                      dataKey="volume_sma_20"
                      stroke="#d97706"
                      dot={false}
                      strokeWidth={1.2}
                      isAnimationActive={false}
                    />
                  )}
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}

        {subChartMode === 'momentum' ? (
          <>
            <div>
              <p className="mb-1 text-[11px] font-medium text-stone-500">RSI (14)</p>
              <div className="h-28 w-full">
                <ResponsiveContainer
                  width="100%"
                  height="100%"
                  initialDimension={{ width: 800, height: 112 }}
                >
                  <LineChart
                    data={chartData}
                    syncId="stock-technicals"
                    margin={{ top: 4, right: 8, left: 4, bottom: 0 }}
                  >
                    <CartesianGrid stroke="#e7e5e4" strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="date" hide />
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
            </div>

            <div>
              <p className="mb-1 text-[11px] font-medium text-stone-500">MACD (12, 26, 9)</p>
              <div className="h-28 w-full">
                <ResponsiveContainer
                  width="100%"
                  height="100%"
                  initialDimension={{ width: 800, height: 112 }}
                >
                  <ComposedChart
                    data={chartData}
                    syncId="stock-technicals"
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
                      {chartData.map((entry) => (
                        <Cell
                          key={entry.date}
                          fill={
                            entry.macd_hist !== null && entry.macd_hist >= 0 ? '#10b981' : '#f43f5e'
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
            </div>
          </>
        ) : (
          <>
            <div>
              <p className="mb-1 text-[11px] font-medium text-stone-500">ADX (14) & DI+ / DI-</p>
              <div className="h-28 w-full">
                <ResponsiveContainer
                  width="100%"
                  height="100%"
                  initialDimension={{ width: 800, height: 112 }}
                >
                  <LineChart
                    data={chartData}
                    syncId="stock-technicals"
                    margin={{ top: 4, right: 8, left: 4, bottom: 0 }}
                  >
                    <CartesianGrid stroke="#e7e5e4" strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="date" hide />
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
                        typeof val === 'number' ? val.toFixed(1) : '—',
                        String(name),
                      ]}
                      labelFormatter={(label: unknown) => formatDate(String(label))}
                    />
                    <ReferenceLine y={25} stroke="#a8a29e" strokeDasharray="3 3" />
                    <Line
                      type="monotone"
                      dataKey="adx_14"
                      name="ADX"
                      stroke="#1c1917"
                      dot={false}
                      strokeWidth={1.6}
                      isAnimationActive={false}
                    />
                    <Line
                      type="monotone"
                      dataKey="plus_di_14"
                      name="DI+"
                      stroke="#059669"
                      dot={false}
                      strokeWidth={1.2}
                      isAnimationActive={false}
                    />
                    <Line
                      type="monotone"
                      dataKey="minus_di_14"
                      name="DI-"
                      stroke="#e11d48"
                      dot={false}
                      strokeWidth={1.2}
                      isAnimationActive={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div>
              <p className="mb-1 text-[11px] font-medium text-stone-500">Drawdown from Peak (%)</p>
              <div className="h-28 w-full">
                <ResponsiveContainer
                  width="100%"
                  height="100%"
                  initialDimension={{ width: 800, height: 112 }}
                >
                  <ComposedChart
                    data={chartData}
                    syncId="stock-technicals"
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
                      tickFormatter={(v: number) => `${v.toFixed(0)}%`}
                      tick={{ fontSize: 10, fill: '#78716c' }}
                      tickLine={false}
                      axisLine={false}
                      width={74}
                      tickCount={3}
                    />
                    <Tooltip
                      formatter={(val: unknown) => [
                        typeof val === 'number' ? `${val.toFixed(2)}%` : '—',
                        'Drawdown',
                      ]}
                      labelFormatter={(label: unknown) => formatDate(String(label))}
                    />
                    <Area
                      type="monotone"
                      dataKey="drawdown_pct_100"
                      stroke="#e11d48"
                      fill="#ffe4e6"
                      strokeWidth={1.5}
                      isAnimationActive={false}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </div>
          </>
        )}
      </div>

      {/* Moving Averages Matrix */}
      <div className="overflow-hidden rounded-xl border border-stone-200">
        <div className="flex items-center justify-between border-b border-stone-100 bg-stone-50/60 px-5 py-3">
          <h3 className="text-sm font-semibold text-stone-900">Moving Averages</h3>
          <span className="text-xs text-stone-500">
            Computed on {data.price_basis === 'adj_close' ? 'Adjusted Close' : 'Raw Close'} (
            {data.range.interval})
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-stone-100 text-left text-sm">
            <thead className="bg-stone-50 text-xs font-medium text-stone-600">
              <tr>
                <th className="px-5 py-2.5">Indicator</th>
                <th className="px-3 py-2.5">Type</th>
                <th className="px-3 py-2.5 text-right">Value</th>
                <th className="px-3 py-2.5 text-right">vs Price</th>
                <th className="px-3 py-2.5">Slope</th>
                <th className="px-5 py-2.5 text-right">Signal</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100 bg-white">
              {summary.moving_averages.map((row) => (
                <MovingAverageRow key={row.key} row={row} />
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

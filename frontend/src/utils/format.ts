export type MetricFormat = 'currency_inr' | 'percent' | 'ratio' | 'number';

const MISSING_DISPLAY = '—';

const MISSING_REASON_LABELS: Record<string, string> = {
  not_computed: 'Metric not yet computed',
  missing_input: 'Required financial line item missing',
  zero_denominator: 'Denominator is zero',
  negative_equity: 'Shareholders’ equity is negative or zero',
  negative_capital_employed: 'Capital employed is negative or zero',
  non_positive_base: 'Base period value is not positive',
  non_positive_earnings: 'Net income is not positive',
  non_positive_ebitda: 'EBITDA is not positive',
  insufficient_quarters: 'Requires 4 consecutive quarterly statements',
  insufficient_history: 'Insufficient annual history',
};

function isValidNumber(value: number | null | undefined): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

/** Formats a rupee value using Indian digit grouping (e.g. ₹1,47,000.50). */
export function formatInr(
  value: number | null | undefined,
  options?: { decimals?: number },
): string {
  if (!isValidNumber(value)) return MISSING_DISPLAY;
  const decimals = options?.decimals ?? 2;
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(value);
}

/** Formats an absolute rupee figure in Crores (1 Cr = 1,00,00,000). */
export function formatInrCrores(
  value: number | null | undefined,
  options?: { withUnit?: boolean },
): string {
  if (!isValidNumber(value)) return MISSING_DISPLAY;
  const crores = value / 1e7;
  const formatted = new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(crores);
  return options?.withUnit === false ? formatted : `₹${formatted} Cr`;
}

/** Formats a signed rupee delta (e.g. +₹70.00 or -₹12.50). */
export function formatSignedInr(value: number | null | undefined): string {
  if (!isValidNumber(value)) return MISSING_DISPLAY;
  const absFormatted = formatInr(Math.abs(value));
  if (value > 0) return `+${absFormatted}`;
  if (value < 0) return `-${absFormatted}`;
  return absFormatted;
}

/** Formats a decimal ratio (0.05 -> +5.00%) as a signed percentage. */
export function formatSignedPercent(fraction: number | null | undefined): string {
  if (!isValidNumber(fraction)) return MISSING_DISPLAY;
  const pct = fraction * 100;
  const formatted = `${Math.abs(pct).toFixed(2)}%`;
  if (pct > 0) return `+${formatted}`;
  if (pct < 0) return `-${formatted}`;
  return formatted;
}

/** Formats a decimal ratio (0.152 -> 15.20%) without a leading '+'. */
export function formatPercent(fraction: number | null | undefined): string {
  if (!isValidNumber(fraction)) return MISSING_DISPLAY;
  return `${(fraction * 100).toFixed(2)}%`;
}

/** Formats a derived metric according to its MetricFormat. */
export function formatMetricValue(value: number | null | undefined, format: MetricFormat): string {
  if (!isValidNumber(value)) return MISSING_DISPLAY;
  if (format === 'currency_inr') return formatInrCrores(value);
  if (format === 'percent') return formatPercent(value);
  if (format === 'ratio') return value.toFixed(2);
  return new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format(value);
}

/** Human-readable explanation for a backend missing_reason code. */
export function formatMissingReason(reason: string | null | undefined): string | undefined {
  if (!reason) return undefined;
  return MISSING_REASON_LABELS[reason] ?? reason.replaceAll('_', ' ');
}

/** Formats large quantities (e.g. volume or market cap) using Indian Lakh / Crore suffixes. */
export function formatIndianCompact(value: number | null | undefined): string {
  if (!isValidNumber(value)) return MISSING_DISPLAY;
  const abs = Math.abs(value);
  const sign = value < 0 ? '-' : '';
  if (abs >= 1e7) return `${sign}${(abs / 1e7).toFixed(2)} Cr`;
  if (abs >= 1e5) return `${sign}${(abs / 1e5).toFixed(2)} L`;
  if (abs >= 1e3) return `${sign}${(abs / 1e3).toFixed(1)} K`;
  return new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 }).format(value);
}

/** Formats an ISO YYYY-MM-DD date safely without timezone day-shifts (e.g. "31 Mar 2026"). */
export function formatDate(isoDate: string | null | undefined): string {
  if (!isoDate) return MISSING_DISPLAY;
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate.trim());
  if (!match) return isoDate;
  const [, y, m, d] = match;
  const utcDate = new Date(Date.UTC(Number(y), Number(m) - 1, Number(d)));
  return new Intl.DateTimeFormat('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(utcDate);
}

/** Short axis tick label for an ISO YYYY-MM-DD date (e.g. "Mar 26" or "31 Mar"). */
export function formatChartAxisDate(isoDate: string, spanDays: number): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate.trim());
  if (!match) return isoDate;
  const [, y, m, d] = match;
  const utcDate = new Date(Date.UTC(Number(y), Number(m) - 1, Number(d)));
  if (spanDays > 370) {
    return new Intl.DateTimeFormat('en-IN', {
      month: 'short',
      year: '2-digit',
      timeZone: 'UTC',
    }).format(utcDate);
  }
  return new Intl.DateTimeFormat('en-IN', {
    day: '2-digit',
    month: 'short',
    timeZone: 'UTC',
  }).format(utcDate);
}

/** Formats a UTC ISO timestamp in the user's locale. */
export function formatDateTime(isoTimestamp: string | null | undefined): string {
  if (!isoTimestamp) return MISSING_DISPLAY;
  const parsed = new Date(isoTimestamp);
  if (Number.isNaN(parsed.getTime())) return isoTimestamp;
  return new Intl.DateTimeFormat('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(parsed);
}

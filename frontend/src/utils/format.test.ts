import { describe, expect, it } from 'vitest';
import {
  formatChartAxisDate,
  formatDate,
  formatIndianCompact,
  formatInr,
  formatInrCrores,
  formatMetricValue,
  formatMissingReason,
  formatPercent,
  formatSignedInr,
  formatSignedPercent,
} from './format.ts';

describe('format helpers', () => {
  it('never zero-fills null or NaN values', () => {
    expect(formatInr(null)).toBe('—');
    expect(formatInr(Number.NaN)).toBe('—');
    expect(formatInrCrores(null)).toBe('—');
    expect(formatSignedInr(undefined)).toBe('—');
    expect(formatSignedPercent(null)).toBe('—');
    expect(formatPercent(null)).toBe('—');
    expect(formatMetricValue(null, 'ratio')).toBe('—');
    expect(formatIndianCompact(null)).toBe('—');
    expect(formatDate(null)).toBe('—');
  });

  it('formats INR with Indian grouping, crores, and signed deltas', () => {
    expect(formatInr(147000.5)).toBe('₹1,47,000.50');
    expect(formatInrCrores(14_700_000_000)).toBe('₹1,470.00 Cr');
    expect(formatInrCrores(25_000_000, { withUnit: false })).toBe('2.50');
    expect(formatSignedInr(70)).toBe('+₹70.00');
    expect(formatSignedInr(-12.5)).toBe('-₹12.50');
    expect(formatSignedInr(0)).toBe('₹0.00');
  });

  it('formats percentages, metric values, and missing reasons', () => {
    expect(formatSignedPercent(0.05123)).toBe('+5.12%');
    expect(formatSignedPercent(-0.025)).toBe('-2.50%');
    expect(formatPercent(0.185)).toBe('18.50%');
    expect(formatMetricValue(0.214, 'percent')).toBe('21.40%');
    expect(formatMetricValue(18.456, 'ratio')).toBe('18.46');
    expect(formatMetricValue(5e9, 'currency_inr')).toBe('₹500.00 Cr');
    expect(formatMissingReason('negative_equity')).toBe('Shareholders’ equity is negative or zero');
    expect(formatMissingReason(null)).toBeUndefined();
  });

  it('formats Indian compact numbers with K, L, and Cr', () => {
    expect(formatIndianCompact(950)).toBe('950');
    expect(formatIndianCompact(12500)).toBe('12.5 K');
    expect(formatIndianCompact(1250000)).toBe('12.50 L');
    expect(formatIndianCompact(25000000)).toBe('2.50 Cr');
  });

  it('formats ISO dates without timezone shifts', () => {
    expect(formatDate('2026-03-31')).toBe('31 Mar 2026');
    expect(formatChartAxisDate('2026-03-31', 90)).toBe('31 Mar');
    expect(formatChartAxisDate('2026-03-31', 800)).toBe('Mar 26');
  });
});

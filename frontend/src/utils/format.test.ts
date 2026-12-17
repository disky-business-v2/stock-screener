import { describe, expect, it } from 'vitest';
import {
  formatChartAxisDate,
  formatDate,
  formatIndianCompact,
  formatInr,
  formatSignedInr,
  formatSignedPercent,
} from './format.ts';

describe('format helpers', () => {
  it('never zero-fills null or NaN values', () => {
    expect(formatInr(null)).toBe('—');
    expect(formatInr(Number.NaN)).toBe('—');
    expect(formatSignedInr(undefined)).toBe('—');
    expect(formatSignedPercent(null)).toBe('—');
    expect(formatIndianCompact(null)).toBe('—');
    expect(formatDate(null)).toBe('—');
  });

  it('formats INR with Indian grouping and signed deltas', () => {
    expect(formatInr(147000.5)).toBe('₹1,47,000.50');
    expect(formatSignedInr(70)).toBe('+₹70.00');
    expect(formatSignedInr(-12.5)).toBe('-₹12.50');
    expect(formatSignedInr(0)).toBe('₹0.00');
  });

  it('formats signed percentages from decimal fractions', () => {
    expect(formatSignedPercent(0.05123)).toBe('+5.12%');
    expect(formatSignedPercent(-0.025)).toBe('-2.50%');
    expect(formatSignedPercent(0)).toBe('0.00%');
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

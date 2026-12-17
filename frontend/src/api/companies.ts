import { apiGet } from './client.ts';
import type { Exchange, PriceCoverageSummary } from './listings.ts';
import type { PeriodType } from './screener.ts';

export type StatementType = 'income' | 'balance_sheet' | 'cash_flow';

export interface CompanyListingItem {
  id: number;
  exchange: Exchange;
  symbol: string;
  currency: string;
  is_active: boolean;
  latest_close: number | null;
  latest_price_date: string | null;
  coverage: PriceCoverageSummary;
}

export interface MetricPointResponse {
  metric: string;
  period_type: PeriodType;
  period_end: string;
  fiscal_year: number;
  fiscal_quarter: number | null;
  period_label: string;
  value: number | null;
  missing_reason: string | null;
}

export interface CompanyDetailResponse {
  id: number;
  name: string;
  isin: string | null;
  sector: string | null;
  industry: string | null;
  listings: CompanyListingItem[];
  latest_metrics: Record<string, MetricPointResponse>;
}

export interface StatementPeriodResponse {
  period_end: string;
  fiscal_year: number;
  fiscal_quarter: number | null;
  period_label: string;
}

export interface StatementCellResponse {
  value: number | null;
  missing_reason: string | null;
  provider: string;
}

export interface StatementRowResponse {
  line_item: string;
  cells: Record<string, StatementCellResponse>;
}

export interface StatementTableResponse {
  statement: StatementType;
  period_type: PeriodType;
  currency: string;
  periods: StatementPeriodResponse[];
  rows: StatementRowResponse[];
}

export interface CompanyStatementsResponse {
  company_id: number;
  company_name: string;
  tables: StatementTableResponse[];
}

export interface CompanyMetricsResponse {
  company_id: number;
  company_name: string;
  metrics: MetricPointResponse[];
}

export function fetchCompanyDetail(
  companyId: number,
  signal?: AbortSignal,
): Promise<CompanyDetailResponse> {
  return apiGet<CompanyDetailResponse>(`/companies/${companyId}`, { signal });
}

export function fetchCompanyStatements(
  companyId: number,
  options?: {
    statement?: StatementType;
    periodType?: Exclude<PeriodType, 'ttm'>;
    signal?: AbortSignal;
  },
): Promise<CompanyStatementsResponse> {
  const params = new URLSearchParams();
  if (options?.statement) params.set('statement', options.statement);
  if (options?.periodType) params.set('period_type', options.periodType);
  const qs = params.toString();
  const path = qs
    ? `/companies/${companyId}/statements?${qs}`
    : `/companies/${companyId}/statements`;
  return apiGet<CompanyStatementsResponse>(path, { signal: options?.signal });
}

export function fetchCompanyMetrics(
  companyId: number,
  options?: { periodType?: PeriodType; signal?: AbortSignal },
): Promise<CompanyMetricsResponse> {
  const params = new URLSearchParams();
  if (options?.periodType) params.set('period_type', options.periodType);
  const qs = params.toString();
  const path = qs ? `/companies/${companyId}/metrics?${qs}` : `/companies/${companyId}/metrics`;
  return apiGet<CompanyMetricsResponse>(path, { signal: options?.signal });
}

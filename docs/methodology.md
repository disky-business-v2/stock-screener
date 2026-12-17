# Financial Calculation Methodology

This document defines how raw financial statements and daily prices are turned into derived
metrics (`metrics` table). All analytics functions are pure and live in
`backend/app/analytics/`.

## 1. Indian Fiscal Year & Quarters

Indian corporate fiscal years run from **1 April to 31 March**:

- A `period_end` date in **April–December** belongs to `fiscal_year = period_end.year + 1`.
- A `period_end` date in **January–March** belongs to `fiscal_year = period_end.year`.
- Example: the year ending `2025-03-31` is `FY2025` (`fiscal_year = 2025`).

Quarters map to calendar months as follows:

| Quarter | Months | Example `period_end` | Display Label |
|---|---|---|---|
| Q1 | April – June | `2025-06-30` | `Q1 FY2026` |
| Q2 | July – September | `2025-09-30` | `Q2 FY2026` |
| Q3 | October – December | `2025-12-31` | `Q3 FY2026` |
| Q4 | January – March | `2026-03-31` | `Q4 FY2026` |

Companies with non-March fiscal year-ends (e.g. December) are mapped onto this same
April–March grid when tagging `fiscal_year` and `fiscal_quarter` so cross-company screening
remains uniform. Annual metrics store `fiscal_quarter = NULL`.

## 2. Raw Label Normalization

Raw `statement_line_items` keep each provider's exact `line_item` label and currency units
(absolute rupees). Before computing ratios, `normalize_label()` lowercases each label and
strips non-alphanumeric characters (so `"Total Revenue"` and `"TotalRevenue"` match the same
key), then picks the first non-null alias in priority order:

| Canonical Field | Statement | Accepted Aliases (in priority order) |
|---|---|---|
| `revenue` | Income | `TotalRevenue`, `OperatingRevenue`, `Revenue` |
| `ebit` | Income | `EBIT`, `OperatingIncome` |
| `ebitda` | Income | `EBITDA`, `NormalizedEBITDA` |
| `pretax_income` | Income | `PretaxIncome`, `IncomeBeforeTax` |
| `tax_expense` | Income | `TaxProvision`, `IncomeTaxExpense` |
| `interest_expense` | Income | `InterestExpense`, `InterestExpenseNonOperating` |
| `net_income` | Income | `NetIncome`, `NetIncomeCommonStockholders`, `NetIncomeContinuousOperations`, `NetIncomeFromContinuingAndDiscontinuedOperation` |
| `total_assets` | Balance Sheet | `TotalAssets` |
| `current_assets` | Balance Sheet | `CurrentAssets`, `TotalCurrentAssets` |
| `current_liabilities` | Balance Sheet | `CurrentLiabilities`, `TotalCurrentLiabilities` |
| `total_equity` | Balance Sheet | `StockholdersEquity`, `CommonEquity`, `CommonStockEquity`, `TotalStockholdersEquity`, `TotalEquityGrossMinorityInterest` |
| `total_debt` | Balance Sheet | `TotalDebt`; fallback `LongTermDebt + CurrentDebt` |
| `cash_and_equivalents` | Balance Sheet | `CashAndCashEquivalents`, `CashCashEquivalentsAndShortTermInvestments`, `CashAndShortTermInvestments`, `Cash` |
| `shares_outstanding` | Balance Sheet / Income | BS: `OrdinarySharesNumber`, `ShareIssued`; fallback Income: `DilutedAverageShares`, `BasicAverageShares` |
| `operating_cash_flow` | Cash Flow | `OperatingCashFlow`, `CashFlowFromContinuingOperatingActivities`, `NetCashProvidedByOperatingActivities` |
| `capex` | Cash Flow | `CapitalExpenditure`, `CapitalExpenditures`, `PurchaseOfPPE` |
| `free_cash_flow` | Cash Flow | `FreeCashFlow`; fallback `operating_cash_flow - abs(capex)` |

### Sign Conventions
- Providers sometimes report `CapitalExpenditure` as a negative cash outflow and sometimes as
  a positive number. When `FreeCashFlow` is not directly reported, it is computed as
  `operating_cash_flow - abs(capex)`.
- `InterestExpense` is similarly normalized via `abs(interest_expense)` when computing
  `interest_coverage`.

## 3. Trailing Twelve Months (TTM)

TTM snapshots are computed from quarterly statements (`PeriodType.QUARTERLY`) as of a
quarter-end `period_end`:

1. **Consecutiveness check:** The 4 quarterly snapshots ending at `period_end` must step
   strictly by `+1` Indian fiscal quarter (`FiscalPeriod.next_quarter()`) with consecutive
   `period_end` gaps between 60 and 120 days. A missing quarter never causes non-adjacent
   quarters to be summed (`missing_reason = "insufficient_quarters"`).
2. **Flow items** (`revenue`, `ebit`, `ebitda`, `pretax_income`, `tax_expense`,
   `interest_expense`, `net_income`, `operating_cash_flow`, `capex`, `free_cash_flow`):
   summed across all 4 quarters. If any of the 4 quarters has a `NULL` value for a flow item,
   the TTM total for that item is `NULL` (`missing_reason = "missing_input"`).
3. **Point-in-time items** (`total_assets`, `current_assets`, `current_liabilities`,
   `total_equity`, `total_debt`, `cash_and_equivalents`, `shares_outstanding`): taken from the
   **latest quarter's balance sheet** as of `period_end` (never summed).
4. **Period tags:** TTM metrics are stored with `period_type = "ttm"` and the `fiscal_year` and
   `fiscal_quarter` of `period_end`.

## 4. Ratios, Growth & Valuation Formulas

All percentage ratios and growth rates are stored as **decimals** (e.g. `0.15` for 15%).

### Profitability & Cash Flow
- `operating_margin` = `ebit / revenue`
- `ebitda_margin` = `ebitda / revenue`
- `net_profit_margin` = `net_income / revenue`
- `fcf_margin` = `free_cash_flow / revenue`
- `cfo_to_net_income` = `operating_cash_flow / net_income` (requires `net_income > 0`)
- `interest_coverage` = `ebit / abs(interest_expense)`

### Returns, Leverage & Liquidity (Annual & TTM)
Return ratios use the period's closing (latest) balance sheet so single-year and 4-quarter TTM
computations do not fail when a 5th-back balance sheet is unavailable:
- `roe` = `net_income / total_equity` (requires `total_equity > 0`)
- `roce` = `ebit / capital_employed`, where `capital_employed = total_assets - current_liabilities`
  (falling back to `total_equity + total_debt` when current assets/liabilities breakdown is missing;
  requires `capital_employed > 0`)
- `roa` = `net_income / total_assets`
- `debt_to_equity` = `total_debt / total_equity` (requires `total_equity > 0`)
- `net_debt` = `total_debt - cash_and_equivalents`
- `current_ratio` = `current_assets / current_liabilities`

### Growth (Annual Series)
- `revenue_growth_yoy` = `(revenue_t - revenue_{t-1}) / revenue_{t-1}` (requires `revenue_{t-1} > 0`)
- `net_income_growth_yoy` = `(net_income_t - net_income_{t-1}) / net_income_{t-1}` (requires `net_income_{t-1} > 0`)
- `revenue_cagr_3y` = `(revenue_t / revenue_{t-3}) ** (1 / 3) - 1` (requires both > 0 and exact 3-FY gap)
- `net_income_cagr_3y` = `(net_income_t / net_income_{t-3}) ** (1 / 3) - 1` (requires both > 0 and exact 3-FY gap)

### Valuation Multiples (Latest Close + Fundamentals)
- `market_cap` = `latest_close * shares_outstanding` (requires `shares_outstanding > 0` and `latest_close >= 0`)
- `pe_ratio` = `market_cap / net_income` (requires `net_income > 0`)
- `pb_ratio` = `market_cap / total_equity` (requires `total_equity > 0`)
- `ev_to_ebitda` = `(market_cap + total_debt - cash_and_equivalents) / ebitda` (requires `ebitda > 0`)

## 5. Missing Data Policy (`missing_reason`)

Missing values are **never** replaced with zero. When a metric cannot be computed, `value` is
`NULL` and `missing_reason` is one of:

| Code | Meaning |
|---|---|
| `missing_input` | One or more required statement line items or price inputs are `NULL` / absent |
| `zero_denominator` | Denominator equals zero |
| `negative_equity` | `total_equity < 0`, making ROE / P/B / Debt-to-Equity meaningless |
| `negative_capital_employed` | `capital_employed < 0`, making ROCE meaningless |
| `non_positive_base` | Base or end value is `<= 0` for YoY growth or CAGR |
| `non_positive_earnings` | `net_income <= 0` for P/E or `CFO / Net Income` |
| `non_positive_ebitda` | `ebitda <= 0` for EV/EBITDA |
| `insufficient_quarters` | Fewer than 4 consecutive quarterly statements exist for TTM |
| `insufficient_history` | Prior-year or 3-year-prior annual period is missing for growth/CAGR |

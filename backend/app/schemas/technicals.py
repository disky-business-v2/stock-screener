import datetime as dt

from pydantic import BaseModel

from app.analytics.technicals import PriceBasis
from app.schemas.prices import ListingSummary, PriceCoverageSummary, PriceRangeMetadata


class TechnicalBarResponse(BaseModel):
    date: dt.date
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    volume: int | None
    sma_20: float | None
    sma_50: float | None
    sma_100: float | None
    sma_200: float | None
    ema_20: float | None
    ema_50: float | None
    ema_200: float | None
    bb_upper: float | None
    bb_middle: float | None
    bb_lower: float | None
    bb_bandwidth: float | None
    supertrend: float | None
    supertrend_direction: int | None
    rsi_14: float | None
    macd: float | None
    macd_signal: float | None
    macd_hist: float | None
    adx_14: float | None
    plus_di_14: float | None
    minus_di_14: float | None
    atr_14: float | None
    atr_pct: float | None
    volume_sma_20: float | None
    relative_volume: float | None
    obv: float | None
    obv_sma_20: float | None
    cmf_20: float | None
    drawdown_pct: float | None


class MovingAverageStatusResponse(BaseModel):
    key: str
    label: str
    kind: str
    period: int
    value: float | None
    pct_diff: float | None
    slope: str | None
    position: str | None


class TechnicalSummaryResponse(BaseModel):
    latest_price: float | None
    latest_date: dt.date | None
    trend_regime: str
    golden_cross: bool | None
    supertrend_signal: str | None
    rsi_14: float | None
    weekly_rsi_14: float | None
    macd: float | None
    macd_signal: float | None
    macd_hist: float | None
    adx_14: float | None
    plus_di_14: float | None
    minus_di_14: float | None
    atr_14: float | None
    atr_pct: float | None
    volume: int | None
    volume_sma_20: float | None
    relative_volume: float | None
    obv_trend: str | None
    cmf_20: float | None
    high_52w: float | None
    low_52w: float | None
    pct_from_52w_high: float | None
    pct_from_52w_low: float | None
    ath_price: float | None
    ath_date: dt.date | None
    drawdown_from_ath_pct: float | None
    return_3m: float | None
    return_6m: float | None
    return_1y: float | None
    return_3y_cagr: float | None
    annualized_volatility_1y: float | None
    moving_averages: list[MovingAverageStatusResponse]


class ListingTechnicalsResponse(BaseModel):
    listing: ListingSummary
    coverage: PriceCoverageSummary
    range: PriceRangeMetadata
    price_basis: PriceBasis
    summary: TechnicalSummaryResponse
    bars: list[TechnicalBarResponse]

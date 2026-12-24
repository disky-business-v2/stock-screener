"""Pure technical analysis indicators and summary signals on OHLCV price series.

All functions here are pure and database-free. Missing inputs remain None, never zero-filled.
"""

import datetime as dt
import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

import pandas as pd

from app.analytics.prices import PriceBar, PriceBarLike, PriceInterval, resample_bars
from app.repositories._values import clean_float, clean_int

_MA_PERIODS: tuple[int, ...] = (20, 50, 100, 200)
_TRADING_DAYS_PER_YEAR = 252


class PriceBasis(StrEnum):
    ADJ_CLOSE = "adj_close"
    CLOSE = "close"


@dataclass(frozen=True, slots=True)
class TechnicalBar:
    """One bar with OHLCV and derived technical indicator values."""

    date: dt.date
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    volume: int | None
    sma_20: float | None = None
    sma_50: float | None = None
    sma_100: float | None = None
    sma_200: float | None = None
    ema_20: float | None = None
    ema_50: float | None = None
    ema_200: float | None = None
    bb_upper: float | None = None
    bb_middle: float | None = None
    bb_lower: float | None = None
    bb_bandwidth: float | None = None
    supertrend: float | None = None
    supertrend_direction: int | None = None
    rsi_14: float | None = None
    macd: float | None = None
    macd_signal: float | None = None
    macd_hist: float | None = None
    adx_14: float | None = None
    plus_di_14: float | None = None
    minus_di_14: float | None = None
    atr_14: float | None = None
    atr_pct: float | None = None
    volume_sma_20: float | None = None
    relative_volume: float | None = None
    obv: float | None = None
    obv_sma_20: float | None = None
    cmf_20: float | None = None
    drawdown_pct: float | None = None


@dataclass(frozen=True, slots=True)
class MovingAverageStatus:
    """Latest value and price relationship for one moving average."""

    key: str
    label: str
    kind: str
    period: int
    value: float | None
    pct_diff: float | None
    slope: str | None
    position: str | None


@dataclass(frozen=True, slots=True)
class TechnicalSummary:
    """Snapshot of long-term trend, momentum, volatility, volume, and range signals."""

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
    moving_averages: tuple[MovingAverageStatus, ...]


@dataclass(frozen=True, slots=True)
class TechnicalAnalysisResult:
    """Complete indicator series (sliced to display range) and latest summary."""

    bars: list[TechnicalBar]
    summary: TechnicalSummary


def adjust_bars_for_basis(
    bars: Sequence[PriceBarLike], price_basis: PriceBasis = PriceBasis.ADJ_CLOSE
) -> list[PriceBar]:
    """Normalize OHLC bars to the requested price basis, preserving dates and missing values.

    When `price_basis == ADJ_CLOSE`, `close` becomes `adj_close` (falling back to `close` if
    `adj_close` is missing) and `open`/`high`/`low` are scaled by `adj_close / close` so
    multi-year OHLC indicators remain continuous across splits and dividends.
    """
    if not bars:
        return []

    ordered = sorted(bars, key=lambda bar: bar.date)
    adjusted: list[PriceBar] = []
    for bar in ordered:
        raw_open = clean_float(bar.open)
        raw_high = clean_float(bar.high)
        raw_low = clean_float(bar.low)
        raw_close = clean_float(bar.close)
        adj_close = clean_float(bar.adj_close)
        volume = clean_int(bar.volume)

        if price_basis == PriceBasis.CLOSE:
            adjusted.append(
                PriceBar(
                    date=bar.date,
                    open=raw_open,
                    high=raw_high,
                    low=raw_low,
                    close=raw_close,
                    adj_close=adj_close,
                    volume=volume,
                )
            )
            continue

        target_close = adj_close if adj_close is not None else raw_close
        factor = (
            adj_close / raw_close
            if adj_close is not None and raw_close is not None and raw_close > 0
            else 1.0
        )
        adjusted.append(
            PriceBar(
                date=bar.date,
                open=raw_open * factor if raw_open is not None else None,
                high=raw_high * factor if raw_high is not None else None,
                low=raw_low * factor if raw_low is not None else None,
                close=target_close,
                adj_close=adj_close,
                volume=volume,
            )
        )
    return adjusted


def _to_frame(bars: Sequence[PriceBar]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": [b.date for b in bars],
            "open": pd.Series([b.open for b in bars], dtype="float64"),
            "high": pd.Series([b.high for b in bars], dtype="float64"),
            "low": pd.Series([b.low for b in bars], dtype="float64"),
            "close": pd.Series([b.close for b in bars], dtype="float64"),
            "volume": pd.Series([b.volume for b in bars], dtype="float64"),
        }
    )


def _wilder_ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()


def _compute_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gains = delta.clip(lower=0.0)
    losses = (-delta).clip(lower=0.0)
    avg_gain = _wilder_ema(gains, period)
    avg_loss = _wilder_ema(losses, period)
    rs = avg_gain / avg_loss.replace(0.0, float("nan"))
    rsi = 100.0 - (100.0 / (1.0 + rs))
    # Where avg_loss == 0 and avg_gain > 0 -> RSI is 100; both 0 -> 50
    zero_loss = (avg_loss == 0.0) & avg_gain.notna()
    both_zero = zero_loss & (avg_gain == 0.0)
    rsi = rsi.where(~zero_loss, 100.0)
    rsi = rsi.where(~both_zero, 50.0)
    return rsi


def _compute_true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    prev_close = close.shift(1)
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    return pd.concat([tr1, tr2, tr3], axis=1).max(axis=1, skipna=False)


def _compute_adx(
    high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14
) -> tuple[pd.Series, pd.Series, pd.Series]:
    tr = _compute_true_range(high, low, close)
    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = up_move.where((up_move > down_move) & (up_move > 0.0), 0.0)
    minus_dm = down_move.where((down_move > up_move) & (down_move > 0.0), 0.0)
    valid_hl = high.notna() & low.notna() & high.shift(1).notna() & low.shift(1).notna()
    plus_dm = plus_dm.where(valid_hl, float("nan"))
    minus_dm = minus_dm.where(valid_hl, float("nan"))

    atr = _wilder_ema(tr, period)
    plus_di = 100.0 * (_wilder_ema(plus_dm, period) / atr.replace(0.0, float("nan")))
    minus_di = 100.0 * (_wilder_ema(minus_dm, period) / atr.replace(0.0, float("nan")))
    dx = 100.0 * ((plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, float("nan")))
    adx = _wilder_ema(dx, period)
    return adx, plus_di, minus_di


def _compute_supertrend(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 10,
    multiplier: float = 3.0,
) -> tuple[pd.Series, pd.Series]:
    tr = _compute_true_range(high, low, close)
    atr = _wilder_ema(tr, period)
    hl2 = (high + low) / 2.0
    upper_basic = hl2 + multiplier * atr
    lower_basic = hl2 - multiplier * atr

    n = len(close)
    final_upper = [float("nan")] * n
    final_lower = [float("nan")] * n
    supertrend = [float("nan")] * n
    direction: list[float] = [float("nan")] * n

    closes = close.tolist()
    ub_list = upper_basic.tolist()
    lb_list = lower_basic.tolist()

    first_valid: int | None = None
    for i in range(n):
        if math.isnan(ub_list[i]) or math.isnan(lb_list[i]) or math.isnan(closes[i]):
            continue
        if first_valid is None:
            first_valid = i
            final_upper[i] = ub_list[i]
            final_lower[i] = lb_list[i]
            direction[i] = 1.0 if closes[i] >= hl2.iloc[i] else -1.0
            supertrend[i] = final_lower[i] if direction[i] > 0 else final_upper[i]
            continue

        prev_fu = final_upper[i - 1]
        prev_fl = final_lower[i - 1]
        prev_close = closes[i - 1]

        if not math.isnan(prev_fu) and (ub_list[i] < prev_fu or prev_close > prev_fu):
            final_upper[i] = ub_list[i]
        else:
            final_upper[i] = prev_fu if not math.isnan(prev_fu) else ub_list[i]

        if not math.isnan(prev_fl) and (lb_list[i] > prev_fl or prev_close < prev_fl):
            final_lower[i] = lb_list[i]
        else:
            final_lower[i] = prev_fl if not math.isnan(prev_fl) else lb_list[i]

        prev_st = supertrend[i - 1]
        if prev_st == prev_fu:
            if closes[i] <= final_upper[i]:
                direction[i] = -1.0
                supertrend[i] = final_upper[i]
            else:
                direction[i] = 1.0
                supertrend[i] = final_lower[i]
        else:
            if closes[i] >= final_lower[i]:
                direction[i] = 1.0
                supertrend[i] = final_lower[i]
            else:
                direction[i] = -1.0
                supertrend[i] = final_upper[i]

    return (
        pd.Series(supertrend, index=close.index, dtype="float64"),
        pd.Series(direction, index=close.index, dtype="float64"),
    )


def _compute_obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    closes = close.tolist()
    vols = volume.tolist()
    out: list[float] = [float("nan")] * len(closes)
    running: float | None = None
    prev_close: float | None = None

    for i, (c, v) in enumerate(zip(closes, vols, strict=True)):
        if math.isnan(c):
            continue
        if prev_close is None:
            if not math.isnan(v):
                running = 0.0
                out[i] = running
            prev_close = c
            continue
        if math.isnan(v):
            prev_close = c
            continue
        if running is None:
            running = 0.0
        if c > prev_close:
            running += v
        elif c < prev_close:
            running -= v
        out[i] = running
        prev_close = c

    return pd.Series(out, index=close.index, dtype="float64")


def _compute_cmf(
    high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series, period: int = 20
) -> pd.Series:
    hl_range = (high - low).replace(0.0, float("nan"))
    mfm = ((close - low) - (high - close)) / hl_range
    mfv = mfm * volume
    vol_sum = volume.rolling(window=period, min_periods=period).sum().replace(0.0, float("nan"))
    mfv_sum = mfv.rolling(window=period, min_periods=period).sum()
    return mfv_sum / vol_sum


def _compute_indicator_frame(bars: Sequence[PriceBar]) -> pd.DataFrame:
    df = _to_frame(bars)
    if df.empty:
        return df

    close = df["close"]
    high = df["high"]
    low = df["low"]
    volume = df["volume"]

    for period in _MA_PERIODS:
        df[f"sma_{period}"] = close.rolling(window=period, min_periods=period).mean()
        if period in (20, 50, 200):
            df[f"ema_{period}"] = close.ewm(span=period, adjust=False, min_periods=period).mean()

    bb_mid = df["sma_20"]
    bb_std = close.rolling(window=20, min_periods=20).std(ddof=0)
    df["bb_middle"] = bb_mid
    df["bb_upper"] = bb_mid + 2.0 * bb_std
    df["bb_lower"] = bb_mid - 2.0 * bb_std
    df["bb_bandwidth"] = (df["bb_upper"] - df["bb_lower"]) / bb_mid.replace(0.0, float("nan"))

    st, st_dir = _compute_supertrend(high, low, close, period=10, multiplier=3.0)
    df["supertrend"] = st
    df["supertrend_direction"] = st_dir

    df["rsi_14"] = _compute_rsi(close, period=14)

    ema_12 = close.ewm(span=12, adjust=False, min_periods=12).mean()
    ema_26 = close.ewm(span=26, adjust=False, min_periods=26).mean()
    macd = ema_12 - ema_26
    macd_signal = macd.ewm(span=9, adjust=False, min_periods=9).mean()
    df["macd"] = macd
    df["macd_signal"] = macd_signal
    df["macd_hist"] = macd - macd_signal

    adx, plus_di, minus_di = _compute_adx(high, low, close, period=14)
    df["adx_14"] = adx
    df["plus_di_14"] = plus_di
    df["minus_di_14"] = minus_di

    tr = _compute_true_range(high, low, close)
    atr = _wilder_ema(tr, 14)
    df["atr_14"] = atr
    df["atr_pct"] = atr / close.replace(0.0, float("nan"))

    vol_sma = volume.rolling(window=20, min_periods=20).mean()
    df["volume_sma_20"] = vol_sma
    df["relative_volume"] = volume / vol_sma.replace(0.0, float("nan"))

    obv = _compute_obv(close, volume)
    df["obv"] = obv
    df["obv_sma_20"] = obv.rolling(window=20, min_periods=20).mean()

    df["cmf_20"] = _compute_cmf(high, low, close, volume, period=20)

    running_peak = close.cummax()
    df["drawdown_pct"] = (close - running_peak) / running_peak.replace(0.0, float("nan"))
    return df


def _last_valid(series: pd.Series) -> float | None:
    valid = series.dropna()
    if valid.empty:
        return None
    return clean_float(valid.iloc[-1])


def _series_slope(series: pd.Series, lookback: int = 5) -> str | None:
    valid = series.dropna()
    if len(valid) <= lookback:
        return None
    current = clean_float(valid.iloc[-1])
    earlier = clean_float(valid.iloc[-1 - lookback])
    if current is None or earlier is None or earlier == 0:
        return None
    rel_change = (current - earlier) / abs(earlier)
    if rel_change > 0.002:
        return "rising"
    if rel_change < -0.002:
        return "falling"
    return "flat"


def _classify_trend_regime(
    latest_price: float | None, sma_50: float | None, sma_200: float | None, sma_20: float | None
) -> str:
    if latest_price is None:
        return "insufficient_data"
    if sma_50 is not None and sma_200 is not None:
        if latest_price > sma_200 and sma_50 >= sma_200 and latest_price >= sma_50:
            return "bullish"
        if latest_price < sma_200 and sma_50 <= sma_200 and latest_price <= sma_50:
            return "bearish"
        return "neutral"
    if sma_50 is not None:
        if latest_price > sma_50 * 1.01:
            return "bullish"
        if latest_price < sma_50 * 0.99:
            return "bearish"
        return "neutral"
    if sma_20 is not None:
        if latest_price > sma_20 * 1.01:
            return "bullish"
        if latest_price < sma_20 * 0.99:
            return "bearish"
        return "neutral"
    return "insufficient_data"


def _trailing_return(daily_bars: Sequence[PriceBar], offset: pd.DateOffset) -> float | None:
    dated = [(b.date, b.close) for b in daily_bars if b.close is not None and b.close > 0]
    if len(dated) < 2:
        return None
    end_date, end_price = dated[-1]
    target_date = (pd.Timestamp(end_date) - offset).date()
    if dated[0][0] > target_date:
        return None
    candidates = [item for item in dated if item[0] <= target_date]
    if not candidates:
        return None
    _, start_price = candidates[-1]
    return clean_float((end_price - start_price) / start_price)


def _trailing_3y_cagr(daily_bars: Sequence[PriceBar]) -> float | None:
    ret = _trailing_return(daily_bars, pd.DateOffset(years=3))
    if ret is None or ret <= -1.0:
        return None
    return clean_float((1.0 + ret) ** (1.0 / 3.0) - 1.0)


def _annualized_volatility_1y(daily_bars: Sequence[PriceBar]) -> float | None:
    dated = [(b.date, b.close) for b in daily_bars if b.close is not None and b.close > 0]
    if len(dated) < 30:
        return None
    end_date = dated[-1][0]
    start_cutoff = (pd.Timestamp(end_date) - pd.DateOffset(years=1)).date()
    window_closes = [price for d, price in dated if d >= start_cutoff]
    if len(window_closes) < 30:
        return None
    series = pd.Series(window_closes, dtype="float64")
    log_returns = (series / series.shift(1)).apply(
        lambda x: math.log(x) if pd.notna(x) and x > 0 else float("nan")
    )
    std = clean_float(log_returns.dropna().std(ddof=1))
    if std is None:
        return None
    return clean_float(std * math.sqrt(_TRADING_DAYS_PER_YEAR))


def _compute_52w_and_ath(
    daily_bars: Sequence[PriceBar], latest_price: float | None
) -> tuple[
    float | None,
    float | None,
    float | None,
    float | None,
    float | None,
    dt.date | None,
    float | None,
]:
    if not daily_bars:
        return None, None, None, None, None, None, None

    last_date = daily_bars[-1].date
    cutoff_52w = (pd.Timestamp(last_date) - pd.DateOffset(years=1)).date()
    bars_52w = [b for b in daily_bars if b.date >= cutoff_52w]

    highs_52w = [
        v for b in bars_52w for v in [b.high if b.high is not None else b.close] if v is not None
    ]
    lows_52w = [
        v for b in bars_52w for v in [b.low if b.low is not None else b.close] if v is not None
    ]
    high_52w = max(highs_52w) if highs_52w else None
    low_52w = min(lows_52w) if lows_52w else None

    pct_from_52w_high = (
        clean_float((latest_price - high_52w) / high_52w)
        if latest_price is not None and high_52w is not None and high_52w > 0
        else None
    )
    pct_from_52w_low = (
        clean_float((latest_price - low_52w) / low_52w)
        if latest_price is not None and low_52w is not None and low_52w > 0
        else None
    )

    ath_price: float | None = None
    ath_date: dt.date | None = None
    for b in daily_bars:
        candidate = b.high if b.high is not None else b.close
        if candidate is None:
            continue
        if ath_price is None or candidate >= ath_price:
            ath_price = candidate
            ath_date = b.date

    drawdown_from_ath = (
        clean_float((latest_price - ath_price) / ath_price)
        if latest_price is not None and ath_price is not None and ath_price > 0
        else None
    )
    return (
        clean_float(high_52w),
        clean_float(low_52w),
        pct_from_52w_high,
        pct_from_52w_low,
        clean_float(ath_price),
        ath_date,
        drawdown_from_ath,
    )


def _moving_average_matrix(
    df: pd.DataFrame, latest_price: float | None
) -> tuple[MovingAverageStatus, ...]:
    specs: list[tuple[str, str, str, int]] = [
        ("sma_20", "20 SMA", "SMA", 20),
        ("sma_50", "50 SMA", "SMA", 50),
        ("sma_100", "100 SMA", "SMA", 100),
        ("sma_200", "200 SMA", "SMA", 200),
        ("ema_20", "20 EMA", "EMA", 20),
        ("ema_50", "50 EMA", "EMA", 50),
        ("ema_200", "200 EMA", "EMA", 200),
    ]
    rows: list[MovingAverageStatus] = []
    for key, label, kind, period in specs:
        series = df[key] if key in df.columns else pd.Series(dtype="float64")
        val = clean_float(series.iloc[-1]) if not df.empty else None
        pct_diff = (
            clean_float((latest_price - val) / val)
            if latest_price is not None and val is not None and val > 0
            else None
        )
        position: str | None = None
        if latest_price is not None and val is not None:
            position = "above" if latest_price >= val else "below"
        rows.append(
            MovingAverageStatus(
                key=key,
                label=label,
                kind=kind,
                period=period,
                value=val,
                pct_diff=pct_diff,
                slope=_series_slope(series),
                position=position,
            )
        )
    return tuple(rows)


def compute_technical_analysis(
    daily_bars: Sequence[PriceBarLike],
    *,
    interval: PriceInterval = PriceInterval.DAILY,
    price_basis: PriceBasis = PriceBasis.ADJ_CLOSE,
    display_start: dt.date | None = None,
    display_end: dt.date | None = None,
) -> TechnicalAnalysisResult:
    """Compute technical indicators on daily bars (adjusted & resampled) and slice to display.

    `daily_bars` may include extra warm-up bars prior to `display_start` so long-lookback
    indicators (e.g. 200-DMA, 52W High) are accurate from the first bar of the display window.
    Summary metrics reflect history up to `display_end` (or the latest bar if omitted).
    """
    adjusted_daily = adjust_bars_for_basis(daily_bars, price_basis=price_basis)
    if display_end is not None:
        adjusted_daily = [b for b in adjusted_daily if b.date <= display_end]

    if not adjusted_daily:
        empty_summary = TechnicalSummary(
            latest_price=None,
            latest_date=None,
            trend_regime="insufficient_data",
            golden_cross=None,
            supertrend_signal=None,
            rsi_14=None,
            weekly_rsi_14=None,
            macd=None,
            macd_signal=None,
            macd_hist=None,
            adx_14=None,
            plus_di_14=None,
            minus_di_14=None,
            atr_14=None,
            atr_pct=None,
            volume=None,
            volume_sma_20=None,
            relative_volume=None,
            obv_trend=None,
            cmf_20=None,
            high_52w=None,
            low_52w=None,
            pct_from_52w_high=None,
            pct_from_52w_low=None,
            ath_price=None,
            ath_date=None,
            drawdown_from_ath_pct=None,
            return_3m=None,
            return_6m=None,
            return_1y=None,
            return_3y_cagr=None,
            annualized_volatility_1y=None,
            moving_averages=_moving_average_matrix(pd.DataFrame(), None),
        )
        return TechnicalAnalysisResult(bars=[], summary=empty_summary)

    interval_bars = resample_bars(adjusted_daily, interval)
    df = _compute_indicator_frame(interval_bars)

    # Always compute Weekly RSI(14) for long-term momentum context.
    if interval == PriceInterval.WEEKLY:
        weekly_rsi = _last_valid(df["rsi_14"]) if "rsi_14" in df.columns else None
    else:
        weekly_bars = resample_bars(adjusted_daily, PriceInterval.WEEKLY)
        weekly_close = pd.Series([b.close for b in weekly_bars], dtype="float64")
        weekly_rsi = _last_valid(_compute_rsi(weekly_close, period=14))

    last_row = df.iloc[-1]
    latest_price = clean_float(last_row["close"])
    latest_date: dt.date = last_row["date"]
    sma_20 = clean_float(last_row["sma_20"])
    sma_50 = clean_float(last_row["sma_50"])
    sma_200 = clean_float(last_row["sma_200"])

    golden_cross: bool | None = None
    if sma_50 is not None and sma_200 is not None:
        golden_cross = sma_50 > sma_200

    st_dir = clean_float(last_row["supertrend_direction"])
    supertrend_signal: str | None = None
    if st_dir is not None:
        supertrend_signal = "bullish" if st_dir > 0 else "bearish"

    obv_val = clean_float(last_row["obv"])
    obv_sma = clean_float(last_row["obv_sma_20"])
    obv_trend: str | None = None
    if obv_val is not None and obv_sma is not None:
        obv_trend = "rising" if obv_val >= obv_sma else "falling"

    (
        high_52w,
        low_52w,
        pct_from_52w_high,
        pct_from_52w_low,
        ath_price,
        ath_date,
        drawdown_from_ath,
    ) = _compute_52w_and_ath(adjusted_daily, latest_price)

    summary = TechnicalSummary(
        latest_price=latest_price,
        latest_date=latest_date,
        trend_regime=_classify_trend_regime(latest_price, sma_50, sma_200, sma_20),
        golden_cross=golden_cross,
        supertrend_signal=supertrend_signal,
        rsi_14=clean_float(last_row["rsi_14"]),
        weekly_rsi_14=weekly_rsi,
        macd=clean_float(last_row["macd"]),
        macd_signal=clean_float(last_row["macd_signal"]),
        macd_hist=clean_float(last_row["macd_hist"]),
        adx_14=clean_float(last_row["adx_14"]),
        plus_di_14=clean_float(last_row["plus_di_14"]),
        minus_di_14=clean_float(last_row["minus_di_14"]),
        atr_14=clean_float(last_row["atr_14"]),
        atr_pct=clean_float(last_row["atr_pct"]),
        volume=clean_int(last_row["volume"]),
        volume_sma_20=clean_float(last_row["volume_sma_20"]),
        relative_volume=clean_float(last_row["relative_volume"]),
        obv_trend=obv_trend,
        cmf_20=clean_float(last_row["cmf_20"]),
        high_52w=high_52w,
        low_52w=low_52w,
        pct_from_52w_high=pct_from_52w_high,
        pct_from_52w_low=pct_from_52w_low,
        ath_price=ath_price,
        ath_date=ath_date,
        drawdown_from_ath_pct=drawdown_from_ath,
        return_3m=_trailing_return(adjusted_daily, pd.DateOffset(months=3)),
        return_6m=_trailing_return(adjusted_daily, pd.DateOffset(months=6)),
        return_1y=_trailing_return(adjusted_daily, pd.DateOffset(years=1)),
        return_3y_cagr=_trailing_3y_cagr(adjusted_daily),
        annualized_volatility_1y=_annualized_volatility_1y(adjusted_daily),
        moving_averages=_moving_average_matrix(df, latest_price),
    )

    if display_start is not None:
        df = df[df["date"] >= display_start]

    tech_bars = [
        TechnicalBar(
            date=row.date,
            open=clean_float(row.open),
            high=clean_float(row.high),
            low=clean_float(row.low),
            close=clean_float(row.close),
            volume=clean_int(row.volume),
            sma_20=clean_float(row.sma_20),
            sma_50=clean_float(row.sma_50),
            sma_100=clean_float(row.sma_100),
            sma_200=clean_float(row.sma_200),
            ema_20=clean_float(row.ema_20),
            ema_50=clean_float(row.ema_50),
            ema_200=clean_float(row.ema_200),
            bb_upper=clean_float(row.bb_upper),
            bb_middle=clean_float(row.bb_middle),
            bb_lower=clean_float(row.bb_lower),
            bb_bandwidth=clean_float(row.bb_bandwidth),
            supertrend=clean_float(row.supertrend),
            supertrend_direction=clean_int(row.supertrend_direction),
            rsi_14=clean_float(row.rsi_14),
            macd=clean_float(row.macd),
            macd_signal=clean_float(row.macd_signal),
            macd_hist=clean_float(row.macd_hist),
            adx_14=clean_float(row.adx_14),
            plus_di_14=clean_float(row.plus_di_14),
            minus_di_14=clean_float(row.minus_di_14),
            atr_14=clean_float(row.atr_14),
            atr_pct=clean_float(row.atr_pct),
            volume_sma_20=clean_float(row.volume_sma_20),
            relative_volume=clean_float(row.relative_volume),
            obv=clean_float(row.obv),
            obv_sma_20=clean_float(row.obv_sma_20),
            cmf_20=clean_float(row.cmf_20),
            drawdown_pct=clean_float(row.drawdown_pct),
        )
        for row in df.itertuples(index=False)
    ]

    return TechnicalAnalysisResult(bars=tech_bars, summary=summary)

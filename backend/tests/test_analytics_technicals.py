import datetime as dt

import pytest

from app.analytics.prices import PriceInterval
from app.analytics.technicals import (
    PriceBasis,
    adjust_bars_for_basis,
    compute_technical_analysis,
)
from app.domain.market_data import DailyBar


def _make_uptrend_bars(count: int = 260, *, start_price: float = 100.0) -> list[DailyBar]:
    """Generate deterministic trading-day DailyBars in a steady uptrend."""
    bars: list[DailyBar] = []
    day = dt.date(2025, 1, 1)
    price = start_price
    while len(bars) < count:
        if day.weekday() < 5:
            price += 1.0
            bars.append(
                DailyBar(
                    date=day,
                    open=price - 0.5,
                    high=price + 1.5,
                    low=price - 1.5,
                    close=price,
                    adj_close=price,
                    volume=10_000 + len(bars) * 50,
                )
            )
        day += dt.timedelta(days=1)
    return bars


def test_empty_bars_returns_insufficient_data_summary() -> None:
    res = compute_technical_analysis([])
    assert res.bars == []
    assert res.summary.latest_price is None
    assert res.summary.latest_date is None
    assert res.summary.trend_regime == "insufficient_data"
    assert res.summary.golden_cross is None
    assert all(ma.value is None for ma in res.summary.moving_averages)


def test_adjust_bars_scales_ohlc_by_adj_close_ratio() -> None:
    bars = [
        DailyBar(
            date=dt.date(2024, 10, 25),
            open=2000.0,
            high=2040.0,
            low=1980.0,
            close=2020.0,
            adj_close=1010.0,  # 2:1 split-adjusted
            volume=5000,
        ),
        DailyBar(
            date=dt.date(2024, 10, 28),
            open=1010.0,
            high=1030.0,
            low=1000.0,
            close=1020.0,
            adj_close=1020.0,
            volume=8000,
        ),
    ]

    adj = adjust_bars_for_basis(bars, PriceBasis.ADJ_CLOSE)
    assert adj[0].close == pytest.approx(1010.0)
    assert adj[0].open == pytest.approx(1000.0)
    assert adj[0].high == pytest.approx(1020.0)
    assert adj[0].low == pytest.approx(990.0)

    raw = adjust_bars_for_basis(bars, PriceBasis.CLOSE)
    assert raw[0].close == pytest.approx(2020.0)
    assert raw[0].high == pytest.approx(2040.0)


def test_warmup_slice_computes_200_sma_on_first_displayed_bar() -> None:
    bars = _make_uptrend_bars(260)
    display_start = bars[220].date
    display_end = bars[-1].date

    res = compute_technical_analysis(
        bars,
        interval=PriceInterval.DAILY,
        price_basis=PriceBasis.ADJ_CLOSE,
        display_start=display_start,
        display_end=display_end,
    )

    assert len(res.bars) == 40
    assert res.bars[0].date == display_start
    assert res.bars[0].sma_200 is not None
    assert res.bars[0].sma_50 is not None
    assert res.bars[0].rsi_14 is not None
    assert res.bars[0].macd is not None
    assert res.bars[0].adx_14 is not None
    assert res.bars[0].supertrend is not None

    # Steady uptrend -> bullish regime, golden cross, positive RSI > 70, positive MACD
    assert res.summary.trend_regime == "bullish"
    assert res.summary.golden_cross is True
    assert res.summary.supertrend_signal == "bullish"
    assert res.summary.rsi_14 is not None and res.summary.rsi_14 > 70.0
    assert res.summary.weekly_rsi_14 is not None and res.summary.weekly_rsi_14 > 70.0
    assert res.summary.macd_hist is not None
    assert res.summary.high_52w == pytest.approx(bars[-1].high)
    dd_ath = res.summary.drawdown_from_ath_pct
    assert dd_ath is not None and dd_ath <= 0.0
    assert res.summary.return_3m is not None and res.summary.return_3m > 0.0
    assert res.summary.return_6m is not None and res.summary.return_6m > 0.0
    assert res.summary.annualized_volatility_1y is not None
    assert res.summary.obv_trend == "rising"

    ma_keys = [ma.key for ma in res.summary.moving_averages]
    assert ma_keys == [
        "sma_20",
        "sma_50",
        "sma_100",
        "sma_200",
        "ema_20",
        "ema_50",
        "ema_200",
    ]
    assert all(ma.position == "above" for ma in res.summary.moving_averages)
    assert all(ma.slope == "rising" for ma in res.summary.moving_averages)


def test_short_history_leaves_long_indicators_none_never_zero() -> None:
    bars = _make_uptrend_bars(10)
    res = compute_technical_analysis(bars)

    assert len(res.bars) == 10
    last = res.bars[-1]
    assert last.sma_20 is None
    assert last.sma_50 is None
    assert last.sma_200 is None
    assert last.rsi_14 is None
    assert last.macd is None
    assert res.summary.golden_cross is None
    assert res.summary.return_1y is None
    assert res.summary.return_3y_cagr is None


def test_weekly_interval_resampling_computes_weekly_indicators() -> None:
    bars = _make_uptrend_bars(260)
    res = compute_technical_analysis(bars, interval=PriceInterval.WEEKLY)

    assert 40 <= len(res.bars) <= 60
    assert res.summary.weekly_rsi_14 == res.summary.rsi_14
    assert res.bars[-1].sma_20 is not None
    assert res.bars[-1].sma_50 is not None
    # 52 weeks < 200 weeks so sma_200 must stay None
    assert res.bars[-1].sma_200 is None

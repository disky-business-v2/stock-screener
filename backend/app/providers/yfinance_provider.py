"""Yahoo Finance via the unofficial yfinance library (NSE: SYMBOL.NS, BSE: SYMBOL.BO).

yfinance is imported lazily, on first use, so the API server starts quickly.
"""

import datetime as dt
import logging
import math
import re
from collections.abc import Callable, Iterable
from typing import Any, TypeVar

from app.domain.market_data import (
    CompanyProfile,
    CorporateActionIn,
    DailyBar,
    LineItem,
    ListingRef,
)
from app.models.enums import CorporateActionType, Exchange, PeriodType, StatementType
from app.providers.base import (
    MarketDataProvider,
    ProviderError,
    ProviderUnavailableError,
    SymbolNotFoundError,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")

SUFFIXES = {Exchange.NSE: ".NS", Exchange.BSE: ".BO"}

_STATEMENT_GETTERS = {
    StatementType.INCOME: "get_income_stmt",
    StatementType.BALANCE_SHEET: "get_balance_sheet",
    StatementType.CASH_FLOW: "get_cashflow",
}
_FREQUENCIES = {PeriodType.ANNUAL: "yearly", PeriodType.QUARTERLY: "quarterly"}
_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")


def yahoo_ticker(ref: ListingRef) -> str:
    return f"{ref.symbol}{SUFFIXES[ref.exchange]}"


def _default_ticker_factory(ticker: str) -> Any:
    import yfinance as yf

    # Raise instead of logging and returning an empty frame; otherwise a network failure would
    # look exactly like "no new data".
    yf.config.debug.hide_exceptions = False
    return yf.Ticker(ticker)


class YFinanceProvider(MarketDataProvider):
    name = "yfinance"

    def __init__(self, ticker_factory: Callable[[str], Any] | None = None) -> None:
        """`ticker_factory` builds a yfinance.Ticker-like object; tests pass a fake."""
        self._ticker_factory = ticker_factory or _default_ticker_factory

    def get_daily_bars(
        self, ref: ListingRef, *, start: dt.date | None = None, end: dt.date | None = None
    ) -> list[DailyBar]:
        from yfinance.exceptions import YFPricesMissingError

        ticker = self._ticker(ref)
        kwargs: dict[str, Any] = {"interval": "1d", "auto_adjust": False, "actions": False}
        if start is None:
            kwargs["period"] = "max"
        else:
            kwargs["start"] = start
            if end is not None:
                kwargs["end"] = end + dt.timedelta(days=1)  # yfinance's end is exclusive
        try:
            frame = self._call(
                ref, lambda: ticker.history(**kwargs), passthrough=YFPricesMissingError
            )
        except YFPricesMissingError as exc:
            if start is not None:
                return []  # no trading days in the requested range
            raise SymbolNotFoundError(f"{ref}: no price history") from exc

        bars = _bars_from_history(frame)
        if end is not None:
            bars = [bar for bar in bars if bar.date <= end]
        if start is None and not bars:
            raise SymbolNotFoundError(f"{ref}: no price history")
        return bars

    def get_corporate_actions(self, ref: ListingRef) -> list[CorporateActionIn]:
        ticker = self._ticker(ref)
        splits = self._call(ref, lambda: ticker.splits)
        dividends = self._call(ref, lambda: ticker.dividends)
        actions = [
            *_actions_from_series(splits, CorporateActionType.SPLIT),
            *_actions_from_series(dividends, CorporateActionType.DIVIDEND),
        ]
        return sorted(actions, key=lambda a: (a.ex_date, a.action_type))

    def get_profile(self, ref: ListingRef) -> CompanyProfile:
        ticker = self._ticker(ref)
        info: dict[str, Any] = self._call(ref, lambda: ticker.info) or {}
        name = _text(info.get("longName")) or _text(info.get("shortName"))
        if name is None:
            raise SymbolNotFoundError(f"{ref}: no company profile")
        return CompanyProfile(
            name=name,
            isin=_clean_isin(info.get("isin")) or self._lookup_isin(ref, ticker),
            sector=_text(info.get("sector")),
            industry=_text(info.get("industry")),
            currency=_text(info.get("financialCurrency")) or "INR",
        )

    def get_statements(self, ref: ListingRef) -> list[LineItem]:
        ticker = self._ticker(ref)
        info: dict[str, Any] = self._call(ref, lambda: ticker.info) or {}
        currency = _text(info.get("financialCurrency")) or "INR"
        items: list[LineItem] = []
        for statement, getter in _STATEMENT_GETTERS.items():
            for period_type, freq in _FREQUENCIES.items():
                frame = self._call(
                    ref, lambda g=getter, f=freq: getattr(ticker, g)(freq=f, pretty=False)
                )
                items.extend(_line_items_from_frame(frame, statement, period_type, currency))
        return items

    # Helpers ------------------------------------------------------------------------------

    def _ticker(self, ref: ListingRef) -> Any:
        return self._ticker_factory(yahoo_ticker(ref))

    def _lookup_isin(self, ref: ListingRef, ticker: Any) -> str | None:
        # yfinance looks ISINs up on a third-party site; it is slow and often returns "-".
        try:
            return _clean_isin(ticker.isin)
        except Exception:  # noqa: BLE001 - best effort; a missing ISIN is recorded as None
            logger.info("ISIN lookup failed for %s", ref, exc_info=True)
            return None

    def _call(
        self,
        ref: ListingRef,
        fn: Callable[[], T],
        *,
        passthrough: type[BaseException] | None = None,
    ) -> T:
        """Run a yfinance call, translating its exceptions into ProviderError subclasses."""
        from yfinance.exceptions import YFException, YFRateLimitError, YFTickerMissingError

        try:
            return fn()
        except Exception as exc:
            if passthrough is not None and isinstance(exc, passthrough):
                raise
            if isinstance(exc, YFTickerMissingError):
                raise SymbolNotFoundError(f"{ref}: {exc}") from exc
            if isinstance(exc, YFRateLimitError):
                raise ProviderUnavailableError(f"{ref}: rate limited by Yahoo Finance") from exc
            if isinstance(exc, YFException):
                raise ProviderError(f"{ref}: {exc}") from exc
            status = _http_status(exc)
            if status == 404:  # Yahoo answers unknown tickers with a plain HTTP 404
                raise SymbolNotFoundError(f"{ref}: not found on Yahoo Finance") from exc
            if status is not None and 400 <= status < 500 and status != 429:
                raise ProviderError(f"{ref}: HTTP {status} from Yahoo Finance") from exc
            # Anything else is a network or transport failure (or a malformed response).
            raise ProviderUnavailableError(f"{ref}: {type(exc).__name__}: {exc}") from exc


# Pure conversions from pandas objects (kept separate so they are easy to test) ----------------


def _http_status(exc: BaseException) -> int | None:
    """The HTTP status of a requests/curl_cffi HTTPError, if the exception carries one."""
    status = getattr(getattr(exc, "response", None), "status_code", None)
    return status if isinstance(status, int) else None


def _none_if_nan(value: Any) -> float | None:
    if value is None:
        return None
    number = float(value)
    return None if math.isnan(number) else number


def _int_or_none(value: Any) -> int | None:
    number = _none_if_nan(value)
    return None if number is None else int(number)


def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def _clean_isin(value: Any) -> str | None:
    text = _text(value)
    if text is None:
        return None
    text = text.upper()
    return text if _ISIN.match(text) else None


def _column(frame: Any, name: str) -> list[Any]:
    return list(frame[name]) if name in frame.columns else [None] * len(frame)


def _bars_from_history(frame: Any) -> list[DailyBar]:
    """Convert a history() DataFrame (index: exchange-local timestamps) into DailyBars."""
    if frame is None or frame.empty:
        return []
    dates = [ts.date() for ts in frame.index]  # local trading date (index is Asia/Kolkata)
    columns = zip(
        dates,
        _column(frame, "Open"),
        _column(frame, "High"),
        _column(frame, "Low"),
        _column(frame, "Close"),
        _column(frame, "Adj Close"),
        _column(frame, "Volume"),
        strict=True,
    )
    bars = {
        day: DailyBar(
            date=day,
            open=_none_if_nan(o),
            high=_none_if_nan(h),
            low=_none_if_nan(lo),
            close=_none_if_nan(c),
            adj_close=_none_if_nan(ac),
            volume=_int_or_none(v),
        )
        for day, o, h, lo, c, ac, v in columns
    }
    return [bars[day] for day in sorted(bars)]


def _actions_from_series(
    series: Any, action_type: CorporateActionType
) -> Iterable[CorporateActionIn]:
    if series is None:
        return []
    actions = []
    for ts, raw in series.items():
        value = _none_if_nan(raw)
        if value is not None and value > 0:
            actions.append(CorporateActionIn(ts.date(), action_type, value))
    return actions


def _line_items_from_frame(
    frame: Any, statement: StatementType, period_type: PeriodType, currency: str
) -> list[LineItem]:
    """Convert a statement DataFrame (rows: line items, columns: period end dates)."""
    if frame is None or frame.empty:
        return []
    items = []
    for period in frame.columns:
        period_end = period.date() if isinstance(period, dt.datetime) else period
        for label, raw in frame[period].items():
            items.append(
                LineItem(
                    statement=statement,
                    period_type=period_type,
                    period_end=period_end,
                    line_item=str(label),
                    value=_none_if_nan(raw),
                    currency=currency,
                )
            )
    return items


__all__ = ["YFinanceProvider", "yahoo_ticker"]

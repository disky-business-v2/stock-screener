import datetime as dt

# India has no daylight saving, so a fixed offset is exact (and needs no tz database on Windows).
IST = dt.timezone(dt.timedelta(hours=5, minutes=30), name="IST")
MARKET_OPEN_IST = dt.time(9, 15)


def india_today() -> dt.date:
    return dt.datetime.now(IST).date()


def latest_trading_day(now: dt.datetime | None = None) -> dt.date:
    """Return the most recent NSE/BSE trading weekday in IST.

    Weekends map back to Friday; weekdays before 09:15 IST map to the previous weekday.
    """
    current = now.astimezone(IST) if now is not None else dt.datetime.now(IST)
    day = current.date()
    weekday = day.weekday()
    if weekday == 5:  # Saturday -> Friday
        return day - dt.timedelta(days=1)
    if weekday == 6:  # Sunday -> Friday
        return day - dt.timedelta(days=2)
    if current.time() < MARKET_OPEN_IST:
        return day - dt.timedelta(days=3 if weekday == 0 else 1)
    return day

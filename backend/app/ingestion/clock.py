import datetime as dt

# India has no daylight saving, so a fixed offset is exact (and needs no tz database on Windows).
IST = dt.timezone(dt.timedelta(hours=5, minutes=30), name="IST")


def india_today() -> dt.date:
    return dt.datetime.now(IST).date()

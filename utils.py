from datetime import date, timedelta
import holidays as _holidays_lib

_holiday_cache: dict[int, set[date]] = {}


def _get_my_holidays(year: int) -> set[date]:
    """Return Malaysia federal public holidays for a given year (cached)."""
    if year not in _holiday_cache:
        _holiday_cache[year] = set(_holidays_lib.Malaysia(years=year).keys())
    return _holiday_cache[year]


def add_business_days(start_date: date, days: int) -> date:
    """Return the date that is `days` business days after `start_date`.
    Skips weekends and Malaysia federal public holidays (via python-holidays).
    """
    current = start_date
    added = 0
    while added < days:
        current += timedelta(days=1)
        if current.weekday() < 5 and current not in _get_my_holidays(current.year):
            added += 1
    return current


def today_midnight_ms() -> int:
    """Return today's date as a Unix timestamp in milliseconds (midnight local time)."""
    import time
    return int(time.mktime(date.today().timetuple()) * 1000)


def business_days_after_today_ms(days: int) -> int:
    """Return the date `days` business days from today as a ms timestamp."""
    import time
    target = add_business_days(date.today(), days)
    return int(time.mktime(target.timetuple()) * 1000)

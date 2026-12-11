"""Unit conversion, time formatting and the plain-English day summary.

Pure functions with no window code, so they can be tested on their own.
"""
from __future__ import annotations

from datetime import date, datetime

from .models import Day, Forecast


def temp(c: float | None, unit: str) -> int | None:
    if c is None:
        return None
    return int(round(c * 9 / 5 + 32 if unit == "F" else c))


def temp_str(c: float | None, unit: str, empty: str = "--") -> str:
    t = temp(c, unit)
    return empty if t is None else f"{t}°"


def wind_str(kmh: float | None, unit: str) -> str:
    if kmh is None:
        return "--"
    return f"{round(kmh * 0.621371)} mph" if unit == "F" else f"{round(kmh)} km/h"


def clock(t: datetime | None) -> str:
    """9:05 AM style, without a leading zero."""
    if t is None:
        return "--"
    h = t.hour % 12 or 12
    return f"{h}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"


def weekday_label(d: date, today: date) -> str:
    if d == today:
        return "Today"
    return d.strftime("%a")


def week_days(f: Forecast) -> list[Day]:
    """Up to 7 days starting with the place's own today."""
    today = f.local_now().date()
    return [d for d in f.days if d.date >= today][:7]


def day_summary(f: Forecast, unit: str) -> str:
    day = f.today()
    if day is None:
        return "No forecast is available for today yet."
    parts = []
    cond = day.condition.text or "Mixed conditions"
    parts.append(f"{cond} today.")
    if day.high_c is not None and day.low_c is not None:
        parts.append(f"High of {temp_str(day.high_c, unit)}, low of {temp_str(day.low_c, unit)}.")
    if day.precip_chance is not None:
        if day.precip_chance >= 60:
            parts.append(f"Precipitation likely ({day.precip_chance}%).")
        elif day.precip_chance >= 25:
            parts.append(f"{day.precip_chance}% chance of precipitation.")
        else:
            parts.append("Little chance of precipitation.")
    if day.wind_max_kmh is not None:
        mph = day.wind_max_kmh * 0.621371
        if mph >= 25:
            parts.append(f"Windy, gusts near {wind_str(day.wind_max_kmh, unit)}.")
        elif mph >= 12:
            parts.append(f"Breezy, winds up to {wind_str(day.wind_max_kmh, unit)}.")
        else:
            parts.append("Light winds.")
    c = f.current
    if c.feels_like_c is not None and c.temp_c is not None \
            and abs(temp(c.feels_like_c, unit) - temp(c.temp_c, unit)) >= 4:
        parts.append(f"Feels like {temp_str(c.feels_like_c, unit)} right now.")
    return " ".join(parts)

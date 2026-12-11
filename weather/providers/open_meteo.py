"""Open-Meteo (https://open-meteo.com): free forecast and place search, no API key.

Open-Meteo's data is licensed CC BY 4.0, which asks apps to credit it. The
window shows `attribution` with a link to `attribution_url`.
"""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone

from .. import models as M
from ..models import Condition, Current, Day, Forecast, Place
from .base import ProviderError

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
TIMEOUT = 12  # seconds
USER_AGENT = "WeatherApp-desktop/1.0"

# WMO weather interpretation codes -> (kind, text)
WMO = {
    0: (M.CLEAR, "Clear"),
    1: (M.CLEAR, "Mostly clear"),
    2: (M.PARTLY_CLOUDY, "Partly cloudy"),
    3: (M.OVERCAST, "Overcast"),
    45: (M.FOG, "Fog"),
    48: (M.FOG, "Freezing fog"),
    51: (M.DRIZZLE, "Light drizzle"),
    53: (M.DRIZZLE, "Drizzle"),
    55: (M.DRIZZLE, "Heavy drizzle"),
    56: (M.FREEZING_RAIN, "Freezing drizzle"),
    57: (M.FREEZING_RAIN, "Freezing drizzle"),
    61: (M.RAIN, "Light rain"),
    63: (M.RAIN, "Rain"),
    65: (M.HEAVY_RAIN, "Heavy rain"),
    66: (M.FREEZING_RAIN, "Freezing rain"),
    67: (M.FREEZING_RAIN, "Freezing rain"),
    71: (M.SNOW, "Light snow"),
    73: (M.SNOW, "Snow"),
    75: (M.SNOW, "Heavy snow"),
    77: (M.SNOW, "Snow grains"),
    80: (M.RAIN, "Rain showers"),
    81: (M.RAIN, "Rain showers"),
    82: (M.HEAVY_RAIN, "Heavy showers"),
    85: (M.SNOW, "Snow showers"),
    86: (M.SNOW, "Heavy snow showers"),
    95: (M.THUNDER, "Thunderstorms"),
    96: (M.THUNDER, "Thunderstorms, hail"),
    99: (M.THUNDER, "Thunderstorms, hail"),
}

CURRENT_FIELDS = "temperature_2m,apparent_temperature,weather_code,is_day"
DAILY_FIELDS = ("weather_code,temperature_2m_max,temperature_2m_min,"
                "precipitation_probability_max,wind_speed_10m_max,sunrise,sunset")


def condition_for(code) -> Condition:
    try:
        kind, text = WMO[int(code)]
    except (TypeError, ValueError, KeyError):
        return Condition(M.UNKNOWN, "Unavailable")
    return Condition(kind, text)


def _num(seq, i):
    try:
        v = seq[i]
    except (IndexError, TypeError):
        return None
    return None if v is None else float(v)


def _dt(seq, i):
    try:
        return datetime.fromisoformat(seq[i]) if seq[i] else None
    except (IndexError, TypeError, ValueError):
        return None


def parse_forecast(place_id: str, data: dict, fetched_at: datetime | None = None) -> Forecast:
    """Turn an Open-Meteo /v1/forecast JSON body into a Forecast."""
    if not isinstance(data, dict) or "current" not in data:
        raise ProviderError("The weather service sent an unexpected reply.")
    cur = data.get("current") or {}
    current = Current(
        temp_c=_num([cur.get("temperature_2m")], 0),
        feels_like_c=_num([cur.get("apparent_temperature")], 0),
        condition=condition_for(cur.get("weather_code")),
        is_day=bool(cur.get("is_day", 1)),
    )
    daily = data.get("daily") or {}
    days = []
    for i, d in enumerate(daily.get("time") or []):
        try:
            day_date = date.fromisoformat(d)
        except (TypeError, ValueError):
            continue
        codes = daily.get("weather_code") or []
        pc = _num(daily.get("precipitation_probability_max"), i)
        days.append(Day(
            date=day_date,
            condition=condition_for(codes[i] if i < len(codes) else None),
            high_c=_num(daily.get("temperature_2m_max"), i),
            low_c=_num(daily.get("temperature_2m_min"), i),
            precip_chance=None if pc is None else int(round(pc)),
            wind_max_kmh=_num(daily.get("wind_speed_10m_max"), i),
            sunrise=_dt(daily.get("sunrise") or [], i),
            sunset=_dt(daily.get("sunset") or [], i),
        ))
    return Forecast(
        place_id=place_id,
        utc_offset_seconds=int(data.get("utc_offset_seconds") or 0),
        timezone_abbr=data.get("timezone_abbreviation") or "",
        current=current,
        days=days,
        fetched_at=fetched_at or datetime.now(timezone.utc),
    )


def parse_places(data: dict) -> list[Place]:
    out = []
    for r in (data or {}).get("results") or []:
        try:
            out.append(Place(
                id=f"om-{r['id']}",
                name=r["name"],
                latitude=float(r["latitude"]),
                longitude=float(r["longitude"]),
                timezone=r.get("timezone") or "",
                region=r.get("admin1") or "",
                country=r.get("country") or r.get("country_code") or "",
            ))
        except (KeyError, TypeError, ValueError):
            continue
    return out


class OpenMeteoProvider:
    name = "Open-Meteo"
    attribution = "Weather data by Open-Meteo.com"
    attribution_short = "Data: Open-Meteo.com"
    attribution_url = "https://open-meteo.com/"

    def _get(self, url: str, params: dict) -> dict:
        full = f"{url}?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(full, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise ProviderError(f"The weather service returned an error ({e.code}).") from e
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
            raise ProviderError("Can't reach the weather service. Check your connection.") from e
        except (ValueError, UnicodeDecodeError) as e:
            raise ProviderError("The weather service sent an unexpected reply.") from e

    def search_places(self, query: str, limit: int = 8) -> list[Place]:
        query = query.strip()
        if len(query) < 2:
            return []
        data = self._get(GEOCODE_URL, {"name": query, "count": limit,
                                       "language": "en", "format": "json"})
        return parse_places(data)

    def get_forecast(self, place: Place) -> Forecast:
        data = self._get(FORECAST_URL, {
            "latitude": f"{place.latitude:.4f}",
            "longitude": f"{place.longitude:.4f}",
            "current": CURRENT_FIELDS,
            "daily": DAILY_FIELDS,
            "timezone": place.timezone or "auto",
            "forecast_days": 7,
        })
        return parse_forecast(place.id, data)

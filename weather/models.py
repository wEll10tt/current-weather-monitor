"""Plain data objects shared by the weather providers and the window.

Providers turn their own API responses into these objects, so the window never
depends on any one weather service. Temperatures are always stored in Celsius
and wind speeds in km/h; the window converts them for display.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone

# Condition kinds. Every provider maps its own codes onto these, and the icon
# set has one drawing for each.
CLEAR = "clear"
PARTLY_CLOUDY = "partly_cloudy"
CLOUDY = "cloudy"
OVERCAST = "overcast"
FOG = "fog"
DRIZZLE = "drizzle"
RAIN = "rain"
HEAVY_RAIN = "heavy_rain"
FREEZING_RAIN = "freezing_rain"
SNOW = "snow"
THUNDER = "thunder"
UNKNOWN = "unknown"

KINDS = (CLEAR, PARTLY_CLOUDY, CLOUDY, OVERCAST, FOG, DRIZZLE, RAIN, HEAVY_RAIN,
         FREEZING_RAIN, SNOW, THUNDER, UNKNOWN)


@dataclass
class Place:
    """A saved location. `label` is what the person sees and can rename."""
    id: str
    name: str
    latitude: float
    longitude: float
    timezone: str = ""
    region: str = ""        # state / province
    country: str = ""
    label: str = ""

    @property
    def display_name(self) -> str:
        return self.label or self.name

    @property
    def subtitle(self) -> str:
        return ", ".join(p for p in (self.region, self.country) if p)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Place":
        return cls(id=str(d["id"]), name=d["name"], latitude=float(d["latitude"]),
                   longitude=float(d["longitude"]), timezone=d.get("timezone", ""),
                   region=d.get("region", ""), country=d.get("country", ""),
                   label=d.get("label", ""))


@dataclass
class Condition:
    kind: str
    text: str          # e.g. "Partly cloudy"


@dataclass
class Current:
    temp_c: float | None
    feels_like_c: float | None
    condition: Condition
    is_day: bool = True


@dataclass
class Day:
    date: date
    condition: Condition
    high_c: float | None
    low_c: float | None
    precip_chance: int | None = None     # percent
    wind_max_kmh: float | None = None
    sunrise: datetime | None = None       # local wall-clock time at the place
    sunset: datetime | None = None


@dataclass
class Forecast:
    place_id: str
    utc_offset_seconds: int
    timezone_abbr: str
    current: Current
    days: list[Day] = field(default_factory=list)
    fetched_at: datetime | None = None   # UTC

    def local_now(self, now_utc: datetime | None = None) -> datetime:
        """Wall-clock time at the place (naive datetime)."""
        now_utc = now_utc or datetime.now(timezone.utc)
        return (now_utc + timedelta(seconds=self.utc_offset_seconds)).replace(tzinfo=None)

    def today(self) -> Day | None:
        """The forecast day matching the place's own date, if present."""
        local_date = self.local_now().date()
        for d in self.days:
            if d.date == local_date:
                return d
        return self.days[0] if self.days else None

    # ---- cache (de)serialisation -------------------------------------------------
    def to_dict(self) -> dict:
        def day(d: Day) -> dict:
            return {"date": d.date.isoformat(), "kind": d.condition.kind,
                    "text": d.condition.text, "high_c": d.high_c, "low_c": d.low_c,
                    "precip_chance": d.precip_chance, "wind_max_kmh": d.wind_max_kmh,
                    "sunrise": d.sunrise.isoformat() if d.sunrise else None,
                    "sunset": d.sunset.isoformat() if d.sunset else None}
        c = self.current
        return {"place_id": self.place_id, "utc_offset_seconds": self.utc_offset_seconds,
                "timezone_abbr": self.timezone_abbr,
                "current": {"temp_c": c.temp_c, "feels_like_c": c.feels_like_c,
                            "kind": c.condition.kind, "text": c.condition.text,
                            "is_day": c.is_day},
                "days": [day(d) for d in self.days],
                "fetched_at": self.fetched_at.isoformat() if self.fetched_at else None}

    @classmethod
    def from_dict(cls, d: dict) -> "Forecast":
        def dt(s):
            return datetime.fromisoformat(s) if s else None
        c = d["current"]
        return cls(
            place_id=str(d["place_id"]),
            utc_offset_seconds=int(d.get("utc_offset_seconds") or 0),
            timezone_abbr=d.get("timezone_abbr", ""),
            current=Current(c.get("temp_c"), c.get("feels_like_c"),
                            Condition(c.get("kind", UNKNOWN), c.get("text", "")),
                            bool(c.get("is_day", True))),
            days=[Day(date=date.fromisoformat(x["date"]),
                      condition=Condition(x.get("kind", UNKNOWN), x.get("text", "")),
                      high_c=x.get("high_c"), low_c=x.get("low_c"),
                      precip_chance=x.get("precip_chance"),
                      wind_max_kmh=x.get("wind_max_kmh"),
                      sunrise=dt(x.get("sunrise")), sunset=dt(x.get("sunset")))
                  for x in d.get("days", [])],
            fetched_at=dt(d.get("fetched_at")),
        )

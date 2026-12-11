"""Saves settings and the last good forecasts as JSON in the data folder.

data/settings.json  locations, unit, window position, pin
data/cache.json     last successful forecast per location (shown at startup
                    and whenever a refresh fails)
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field

from .models import Forecast, Place

MAX_LOCATIONS = 6


@dataclass
class Settings:
    locations: list[Place] = field(default_factory=list)
    unit: str = "F"                  # "F" or "C"
    pinned: bool = False
    window_x: int | None = None
    window_y: int | None = None

    def to_dict(self) -> dict:
        return {"version": 1, "unit": self.unit, "pinned": self.pinned,
                "window": {"x": self.window_x, "y": self.window_y},
                "locations": [p.to_dict() for p in self.locations]}

    @classmethod
    def from_dict(cls, d: dict) -> "Settings":
        s = cls()
        s.unit = "C" if d.get("unit") == "C" else "F"
        s.pinned = bool(d.get("pinned", False))
        w = d.get("window") or {}
        s.window_x = w.get("x") if isinstance(w.get("x"), int) else None
        s.window_y = w.get("y") if isinstance(w.get("y"), int) else None
        for p in d.get("locations") or []:
            try:
                s.locations.append(Place.from_dict(p))
            except (KeyError, TypeError, ValueError):
                continue
        s.locations = s.locations[:MAX_LOCATIONS]
        return s


def _write_json(path: str, data) -> None:
    """Write atomically so a crash mid-save never leaves a half-written file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _read_json(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


class Store:
    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self.settings_path = os.path.join(data_dir, "settings.json")
        self.cache_path = os.path.join(data_dir, "cache.json")

    def load_settings(self) -> Settings:
        d = _read_json(self.settings_path)
        return Settings.from_dict(d) if isinstance(d, dict) else Settings()

    def save_settings(self, s: Settings) -> None:
        _write_json(self.settings_path, s.to_dict())

    def load_cache(self) -> dict[str, Forecast]:
        d = _read_json(self.cache_path)
        out = {}
        if isinstance(d, dict):
            for pid, f in d.items():
                try:
                    out[pid] = Forecast.from_dict(f)
                except (KeyError, TypeError, ValueError):
                    continue
        return out

    def save_cache(self, cache: dict[str, Forecast]) -> None:
        _write_json(self.cache_path, {k: v.to_dict() for k, v in cache.items()})

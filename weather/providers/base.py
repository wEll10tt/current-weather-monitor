"""The interface every weather provider implements.

To use a different weather service, add a module next to open_meteo.py with a
class that has these methods and attributes, and return it from
`providers.get_provider()`. Nothing in the window needs to change.
"""
from __future__ import annotations

from typing import Protocol

from ..models import Forecast, Place


class ProviderError(Exception):
    """A network or data problem. The message is safe to show to the person."""


class WeatherProvider(Protocol):
    name: str               # e.g. "Open-Meteo"
    attribution: str        # text the provider's terms ask apps to show
    attribution_short: str  # compact version for narrow layouts
    attribution_url: str

    def search_places(self, query: str, limit: int = 8) -> list[Place]:
        """Find places by name. Raises ProviderError."""
        ...

    def get_forecast(self, place: Place) -> Forecast:
        """Current conditions plus the next 7 days. Raises ProviderError."""
        ...

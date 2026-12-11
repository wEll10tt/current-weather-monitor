"""Weather data providers. The window asks for one through get_provider()."""
from .base import ProviderError, WeatherProvider
from .open_meteo import OpenMeteoProvider


def get_provider() -> WeatherProvider:
    return OpenMeteoProvider()


__all__ = ["ProviderError", "WeatherProvider", "OpenMeteoProvider", "get_provider"]

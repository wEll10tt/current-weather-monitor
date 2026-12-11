# Architecture

The window never talks to a weather service directly. It asks a *provider* for plain data objects, so a different service can be added without touching the interface.

```
WeatherApp.pyw ──► weather/ui.py  (Tkinter window: rail, list, details, weekly, settings, search)
                       │
         ┌─────────────┼──────────────┬──────────────┐
         ▼             ▼              ▼              ▼
  formatting.py    icons.py      storage.py     providers/
  (units, times,   (Pillow-drawn (settings.json,  base.py        interface + ProviderError
   day summary)     icons/shapes) cache.json)     open_meteo.py  Open-Meteo implementation
         │                            │              │
         └────────────► models.py ◄───┴──────────────┘
                (Place, Forecast, Current, Day, Condition)
```

| Module | Responsibility |
|---|---|
| `models.py` | Data objects. Temperatures are stored in Celsius and wind in km/h; the window converts for display. Condition *kinds* (clear, rain, snow…) are provider-neutral. |
| `providers/base.py` | The `WeatherProvider` interface: `search_places()`, `get_forecast()`, attribution text and link. Errors are raised as `ProviderError` with a message that's safe to show. |
| `providers/open_meteo.py` | Calls Open-Meteo's forecast and geocoding APIs and maps WMO weather codes onto condition kinds. |
| `providers/__init__.py` | `get_provider()` picks the provider. Change it here to switch services. |
| `formatting.py` | °F/°C, mph/km/h, 12-hour clock, weekday labels, and the plain-English day summary. No window code, so it's unit-tested. |
| `storage.py` | Reads and writes `data/settings.json` and `data/cache.json`. Writes are atomic (temp file + rename). Corrupt or missing files fall back to defaults. |
| `icons.py` | Draws the weather icon set and UI glyphs at 4× size with Pillow, then scales down for smooth edges. Cached. |
| `ui.py` | The window. Network calls run on background threads and report back through a queue that the window checks every 120 ms (Tkinter isn't thread-safe). |

## Times and time zones

Open-Meteo is asked for each place's own time zone, so daily dates, sunrise and sunset come back in local time. Each forecast also carries the place's UTC offset, which the window uses for the "local time" clock and to decide which day is "Today" there. "Updated" times are shown in your PC's time.

## Refresh

- At startup the cached forecast is shown immediately, then a refresh runs.
- After a full refresh the next one is scheduled 20 minutes later, or 3 minutes later if any place failed.
- A place whose refresh failed keeps its last data and is marked with an amber dot.
- Clocks redraw every 30 seconds without a network call.

## Adding another provider

1. Create `providers/<name>.py` with a class that has `name`, `attribution`, `attribution_short`, `attribution_url`, `search_places()` and `get_forecast()` returning `models` objects.
2. Return it from `get_provider()` in `providers/__init__.py`.

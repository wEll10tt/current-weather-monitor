# Current Weather Monitor Desktop App

A small Windows desktop app for keeping an eye on the weather in a few favorite places.

- A compact list of up to 6 locations (3 visible at a time, scroll for more), each with its name, local time, current temperature, condition and icon.
- Click a location to open a side panel with today's high and low, a short forecast summary, sunrise, sunset, chance of precipitation and wind.
- **Weekly** (side rail) widens the window into a 7-day view for every saved place. Click **Collapse**, the tab again, or press Esc to go back.
- **Settings** (side rail): switch °F / °C, add, rename, reorder and remove locations.
- The pin at the top of the rail keeps the window on top of other windows. Unpinned, it behaves like any other window.
- Updates every 20 minutes and shows when it last updated. If an update fails, the last good data stays on screen with an amber dot and a "Couldn't update" note, and the app tries again after 3 minutes.
- Remembers your places, units, window position and pin setting between launches.

Weather data comes from [Open-Meteo](https://open-meteo.com/) (free, no account or key needed). The credit is shown at the bottom of the window, as its license asks.

## Screenshots

The places shown are sample cities.

| Compact view | Location details |
|---|---|
| ![Compact view listing saved places with current temperature and conditions](screenshots/compact.png) | ![Side panel with today's high, low and forecast summary](screenshots/details.png) |

**Weekly view**

![Weekly view with a 7-day forecast for each saved place](screenshots/weekly.png)

| Settings | First launch |
|---|---|
| ![Settings panel with units and saved locations](screenshots/settings.png) | ![First launch with the location search open](screenshots/first_launch.png) |

## Starting it

1. Double-click **Start Weather.bat**.
2. Optional: double-click **Create Desktop Shortcut.bat** to put a "Weather" icon on your desktop.

On the very first launch the app asks for your places: type a city name, then click **+** next to the right result.

### Setting up on another PC

The app needs Python 3.10 or newer from [python.org](https://www.python.org/downloads/). Double-click **Setup.bat** once. It makes a private Python environment in this folder (`.venv`) and installs Pillow into it. Nothing is installed system-wide. **Start Weather.bat** runs Setup automatically if it hasn't been run yet.

## Files

| Path | What it is |
|---|---|
| `Start Weather.bat` | Starts the app |
| `Setup.bat` | One-time setup of the private Python environment |
| `Create Desktop Shortcut.bat` | Adds a desktop shortcut |
| `Run Tests.bat` | Runs the automated tests (no network, doesn't touch your data) |
| `WeatherApp.pyw` | Entry point; logs startup problems to `data/error_log.txt` |
| `weather/` | The app code (see [docs/architecture.md](docs/architecture.md)) |
| `data/settings.json` | Your places, units, window position and pin setting |
| `data/cache.json` | The last forecast that loaded, shown at startup and when offline |

To start fresh, close the app and delete the `data` folder.

## Display scaling

The app is DPI-aware, so it stays sharp at 100%, 125%, 150% and higher. To preview another scaling without changing Windows settings, set `WEATHER_TEST_SCALE` (for example `1.5`) before starting it from a terminal.

## AI-assisted development methodology

This project was built through human-directed, AI-assisted development.

**My role (project owner):**

- Defined the **functional requirements**: up to 6 saved locations with 3 in the compact view, a details panel, a 7-day weekly view, °F by default, each place's local time, a 20-minute refresh with a "last updated" time, an always-on-top pin, a close-only window, and settings that persist between launches.
- Set the **scope limits**: no maps, severe-weather alerts, hourly charts, accounts, minimize button or system tray.
- Set the **visual direction**: a sleek, modern look that feels calm and uncluttered, with a restrained palette, a consistent icon set instead of emoji, understated transitions, and legibility at different Windows display-scaling settings.
- Set the **technical requirements**: Open-Meteo as the first provider with its attribution shown, weather-data access kept separate from the interface, and graceful handling of loading, missing data and network errors.
- **Ran acceptance testing** on my own PC, reported issues, and reviewed the fixes.
- Directed preparation of this public version: excluding personal data and the local Python environment, adding screenshots that use sample cities, and this disclosure.

**Claude Code (Anthropic) supported the software implementation:** writing the Python source, tests and documentation to those requirements, choosing the specific colors, layout details and icon designs within my visual direction, and running checks: the automated tests, live data runs, a simulated network failure, a preview at 150% display scaling, and a memory check over repeated screen redraws.

The requirements, scope, visual direction and development and acceptance decisions came from the project owner. The AI was used as an implementation tool, with its output checked against those criteria.

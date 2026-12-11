"""Tests for the parts with no window: parsing, formatting and saving.

Run with 'Run Tests.bat', or:  python -m unittest discover -s tests -v
They don't use the network and never touch the app's data folder.
"""
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from weather import formatting as fmt  # noqa: E402
from weather import models as M  # noqa: E402
from weather.models import Place  # noqa: E402
from weather.providers.base import ProviderError  # noqa: E402
from weather.providers.open_meteo import condition_for, parse_forecast, parse_places  # noqa: E402
from weather.storage import MAX_LOCATIONS, Settings, Store  # noqa: E402


def sample_response(start: date, offset=-25200):
    days = [(start + timedelta(days=i)).isoformat() for i in range(7)]
    return {
        "utc_offset_seconds": offset,
        "timezone_abbreviation": "MST",
        "current": {"temperature_2m": 10.0, "apparent_temperature": 4.0,
                    "weather_code": 2, "is_day": 1},
        "daily": {
            "time": days,
            "weather_code": [0, 3, 61, 71, 95, 45, None],
            "temperature_2m_max": [17.0, 2.0, 1.0, 4.0, 11.0, 7.0, None],
            "temperature_2m_min": [-0.3, -5.0, -6.0, -1.0, 0.0, 1.0, None],
            "precipitation_probability_max": [3, 11, 80, 40, 2, 4, None],
            "wind_speed_10m_max": [22.6, 21.7, 50.0, 14.8, 9.8, 24.5, None],
            "sunrise": [f"{d}T07:10" for d in days],
            "sunset": [f"{d}T16:35" for d in days],
        },
    }


class OpenMeteoParsing(unittest.TestCase):
    def test_forecast(self):
        today = date(2026, 12, 11)
        f = parse_forecast("x", sample_response(today))
        self.assertEqual(f.current.condition.kind, M.PARTLY_CLOUDY)
        self.assertEqual(len(f.days), 7)
        self.assertEqual(f.days[2].condition.kind, M.RAIN)
        self.assertEqual(f.days[3].condition.kind, M.SNOW)
        self.assertEqual(f.days[4].condition.kind, M.THUNDER)
        self.assertEqual(f.days[6].condition.kind, M.UNKNOWN)   # missing values are tolerated
        self.assertIsNone(f.days[6].high_c)
        self.assertEqual(f.days[0].sunrise, datetime(2026, 12, 11, 7, 10))

    def test_bad_reply(self):
        with self.assertRaises(ProviderError):
            parse_forecast("x", {"error": True})

    def test_unknown_code(self):
        self.assertEqual(condition_for(1234).kind, M.UNKNOWN)
        self.assertEqual(condition_for(None).kind, M.UNKNOWN)

    def test_places(self):
        places = parse_places({"results": [
            {"id": 1, "name": "Denver", "latitude": 39.7, "longitude": -104.9,
             "timezone": "America/Denver", "admin1": "Colorado", "country": "United States"},
            {"id": 2, "name": "Broken"},  # skipped: no coordinates
        ]})
        self.assertEqual(len(places), 1)
        self.assertEqual(places[0].id, "om-1")
        self.assertEqual(places[0].subtitle, "Colorado, United States")


class Formatting(unittest.TestCase):
    def test_temps(self):
        self.assertEqual(fmt.temp(0, "F"), 32)
        self.assertEqual(fmt.temp(100, "F"), 212)
        self.assertEqual(fmt.temp(-0.3, "C"), 0)
        self.assertEqual(fmt.temp_str(None, "F"), "--")
        self.assertEqual(fmt.temp_str(20, "F"), "68°")

    def test_clock(self):
        self.assertEqual(fmt.clock(datetime(2026, 1, 1, 0, 5)), "12:05 AM")
        self.assertEqual(fmt.clock(datetime(2026, 1, 1, 12, 0)), "12:00 PM")
        self.assertEqual(fmt.clock(datetime(2026, 1, 1, 16, 35)), "4:35 PM")

    def test_weekdays_follow_the_place(self):
        # It's 11 Dec 23:30 UTC: already 12 Dec in Tokyo (+9h), still 11 Dec in Denver (-7h)
        now = datetime(2026, 12, 11, 23, 30, tzinfo=timezone.utc)
        tokyo = parse_forecast("t", sample_response(date(2026, 12, 12), offset=9 * 3600))
        self.assertEqual(tokyo.local_now(now).date(), date(2026, 12, 12))
        labels = [fmt.weekday_label(d.date, tokyo.local_now(now).date()) for d in tokyo.days]
        self.assertEqual(labels[:3], ["Today", "Sun", "Mon"])
        denver = parse_forecast("d", sample_response(date(2026, 12, 11)))
        self.assertEqual(denver.local_now(now).date(), date(2026, 12, 11))

    def test_summary(self):
        f = parse_forecast("x", sample_response(datetime.now(timezone.utc).date()))
        f.utc_offset_seconds = 0
        s = fmt.day_summary(f, "F")
        self.assertIn("High of 63°", s)
        self.assertIn("Little chance", s)


class Storage(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(d)
            s = Settings(unit="C", pinned=True, window_x=10, window_y=20)
            s.locations = [Place(f"id{i}", f"City {i}", 1.0, 2.0, "UTC") for i in range(8)]
            store.save_settings(s)
            back = store.load_settings()
            self.assertEqual(back.unit, "C")
            self.assertTrue(back.pinned)
            self.assertEqual((back.window_x, back.window_y), (10, 20))
            self.assertEqual(len(back.locations), MAX_LOCATIONS)  # capped on load

            f = parse_forecast("id0", sample_response(date(2026, 12, 11)))
            store.save_cache({"id0": f})
            c = store.load_cache()["id0"]
            self.assertEqual(c.days[0].high_c, 17.0)
            self.assertEqual(c.current.condition.kind, M.PARTLY_CLOUDY)

    def test_missing_or_corrupt_files(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(d)
            self.assertEqual(store.load_settings().unit, "F")   # Fahrenheit by default
            with open(store.settings_path, "w") as fh:
                fh.write("{not json")
            self.assertEqual(store.load_settings().locations, [])
            self.assertEqual(store.load_cache(), {})


if __name__ == "__main__":
    unittest.main()

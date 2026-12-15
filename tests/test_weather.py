"""Weather for outfit picks: canned Open-Meteo JSON, no network."""

import io
import json
import os
import sys
import http.client
import tempfile
import time
import unittest
import urllib.error
from datetime import date
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server"))

from outfit_buddy import weather  # noqa: E402

DAY = "2026-12-12"
NOON = time.mktime((2026, 12, 12, 12, 0, 0, 0, 0, -1))  # local noon: cache tests never cross a day


def canned(temps, feels=None, rain=None, inches=None, wind=None, gusts=None, day=DAY):
    """An Open-Meteo hourly reply for one day: 24 values per column (a single value fills all)."""
    def column(v, default):
        v = default if v is None else v
        return list(v) if isinstance(v, (list, tuple)) else [v] * 24
    temps = column(temps, 0)
    return {
        "latitude": 40.0, "longitude": -75.0, "timezone": "America/New_York",
        "hourly_units": {"temperature_2m": "°F", "wind_speed_10m": "mp/h"},
        "hourly": {
            "time": ["%sT%02d:00" % (day, h) for h in range(24)],
            "temperature_2m": temps,
            "apparent_temperature": column(feels, None) if feels is not None else temps,
            "precipitation_probability": column(rain, 0),
            "precipitation": column(inches, 0.0),
            "wind_speed_10m": column(wind, 5),
            "wind_gusts_10m": column(gusts, 10),
        },
    }


def swing(low, high):
    """Temperatures that climb from low at 8:00 to high at 15:00, cooler outside the hours out."""
    temps = []
    for h in range(24):
        if h < 8:
            temps.append(low - 10)
        elif h <= 15:
            temps.append(low + (high - low) * (h - 8) / 7)
        elif h <= 20:
            temps.append(high - (high - low) * (h - 15) / 10)
        else:
            temps.append(low - 10)
    return temps


class WeatherTest(unittest.TestCase):
    def setUp(self):
        # No network in tests: any real request fails the test.
        patcher = mock.patch("urllib.request.urlopen", side_effect=AssertionError("network used"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = self.tmp.name
        weather.save_location(self.data, 40.0, -75.0)
        self.calls = 0

    def get(self, raw, vibe=None, now=NOON):
        def fetch(lat, lon):
            self.calls += 1
            self.assertEqual((lat, lon), (40.0, -75.0))
            return raw
        return weather.get_weather(self.data, vibe=vibe, now=now, fetch=fetch,
                                   today=date.fromisoformat(DAY))

    def test_cold_day(self):
        w = self.get(canned(35, feels=29))
        self.assertTrue(w["available"])
        self.assertEqual((w["high"], w["low"]), (35, 35))
        self.assertEqual(w["warmth"], [4, 5])
        self.assertTrue(w["long_sleeves"])
        self.assertFalse(w["shorts_ok"])
        self.assertFalse(w["rain"])
        self.assertFalse(w["layer"])

    def test_hot_day_allows_shorts_but_not_for_church(self):
        raw = canned(swing(76, 88), wind=6)
        w = self.get(raw, vibe="casual")
        self.assertEqual(w["high"], 88)
        self.assertEqual(w["warmth"], [1, 1])
        self.assertTrue(w["shorts_ok"])
        self.assertFalse(w["long_sleeves"])
        self.assertFalse(w["layer"])
        church = self.get(raw, vibe="Church")
        self.assertFalse(church["shorts_ok"])
        self.assertEqual(church["warmth"], [1, 1])
        self.assertTrue(any("church" in n for n in church["notes"]))

    def test_hot_afternoon_after_cool_morning_allows_shorts_and_a_layer(self):
        w = self.get(canned(swing(62, 85)))
        self.assertEqual((w["low"], w["high"]), (62, 85))
        self.assertTrue(w["shorts_ok"])
        self.assertTrue(w["layer"])

    def test_dropped_connection_is_no_weather(self):
        def dropped(lat, lon):
            raise http.client.IncompleteRead(b"")
        w = weather.get_weather(self.data, now=NOON, fetch=dropped)
        self.assertFalse(w["available"])

    def test_bad_reply_is_not_cached(self):
        self.assertFalse(self.get({"hourly": {"time": []}})["available"])
        self.assertTrue(self.get(canned(50), now=NOON + 60)["available"])
        self.assertEqual(self.calls, 2)

    def test_cache_does_not_cross_midnight(self):
        evening = time.mktime((2026, 12, 12, 23, 50, 0, 0, 0, -1))
        self.get(canned(50), now=evening)
        self.get(canned(50), now=evening + 20 * 60)
        self.assertEqual(self.calls, 2)

    def test_mild_day(self):
        w = self.get(canned(65))
        self.assertEqual(w["warmth"], [2, 3])
        self.assertFalse(w["long_sleeves"])
        self.assertFalse(w["shorts_ok"])

    def test_rainy_day(self):
        rain = [0] * 24
        rain[17] = 80
        w = self.get(canned(55, rain=rain, inches=0.01, wind=22))
        self.assertTrue(w["rain"])
        self.assertEqual(w["rain_chance"], 80)
        self.assertTrue(w["windy"])
        self.assertEqual(w["wind_mph"], 22)
        self.assertTrue(any("not-for-rain" in n for n in w["notes"]))

    def test_rain_outside_hours_out_does_not_count(self):
        rain = [0] * 24
        rain[3] = 90
        rain[22] = 90
        w = self.get(canned(55, rain=rain))
        self.assertFalse(w["rain"])
        self.assertEqual(w["rain_chance"], 0)

    def test_big_swing_day_adds_a_layer(self):
        w = self.get(canned(swing(40, 68)))
        self.assertEqual((w["low"], w["high"]), (40, 68))
        self.assertTrue(w["layer"])
        self.assertTrue(any("layer" in n for n in w["notes"]))
        small = self.get(canned(swing(60, 70)), now=NOON + 31 * 60)
        self.assertFalse(small["layer"])

    def test_offline_day_is_no_weather(self):
        def offline(lat, lon):
            raise urllib.error.URLError("no route to host")
        w = weather.get_weather(self.data, now=NOON, fetch=offline)
        self.assertFalse(w["available"])
        self.assertIn("offline", w["reason"])
        self.assertNotIn("warmth", w)

    def test_offline_through_real_fetch_is_no_weather(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("network unreachable")):
            w = weather.get_weather(self.data, now=NOON)
        self.assertFalse(w["available"])

    def test_no_location_is_no_weather(self):
        with tempfile.TemporaryDirectory() as empty:
            w = weather.get_weather(empty, fetch=lambda lat, lon: self.fail("fetched"))
        self.assertFalse(w["available"])
        self.assertIn("location", w["reason"])

    def test_bad_forecast_is_no_weather(self):
        w = self.get({"hourly": {"time": []}})
        self.assertFalse(w["available"])

    def test_cache_lasts_30_minutes(self):
        raw = canned(50)
        self.get(raw, now=NOON)
        self.get(raw, now=NOON + 29 * 60)
        self.assertEqual(self.calls, 1)
        self.get(raw, now=NOON + 31 * 60)
        self.assertEqual(self.calls, 2)

    def test_new_location_skips_the_cache(self):
        self.get(canned(50), now=NOON)
        weather.save_location(self.data, 41.0, -75.0)
        seen = []
        weather.get_weather(self.data, now=1001.0, fetch=lambda lat, lon: seen.append(lat) or canned(50))
        self.assertEqual(seen, [41.0])

    def test_out_hours_come_from_settings(self):
        weather.save_location(self.data, 40.0, -75.0, out_hours=(18, 22))
        temps = [90] * 18 + [70] + [40] * 5  # the hot afternoon is before the hours out
        w = self.get(canned(temps))
        self.assertEqual(w["hours"], "18:00-22:00")
        self.assertEqual((w["high"], w["low"]), (70, 40))

    def test_save_location_keeps_other_settings(self):
        path = os.path.join(self.data, weather.SETTINGS_FILE)
        with open(path, "w") as f:
            json.dump({"latitude": 1, "longitude": 2, "shoes_few_pairs": True}, f)
        weather.save_location(self.data, 40.5, -74.5)
        with open(path) as f:
            settings = json.load(f)
        self.assertEqual(settings["shoes_few_pairs"], True)
        self.assertEqual((settings["latitude"], settings["longitude"]), (40.5, -74.5))
        with self.assertRaises(ValueError):
            weather.save_location(self.data, 100, 0)

    def test_fetch_asks_for_fahrenheit_and_reads_reply(self):
        body = json.dumps(canned(50)).encode()
        seen = {}

        def urlopen(url, timeout=None):
            seen["url"] = url
            return io.BytesIO(body)

        with mock.patch("urllib.request.urlopen", side_effect=urlopen):
            raw = weather.fetch_forecast(40.0, -75.0)
        self.assertIn("temperature_unit=fahrenheit", seen["url"])
        self.assertIn("wind_speed_unit=mph", seen["url"])
        self.assertIn("precipitation_probability", seen["url"])
        self.assertEqual(raw["hourly"]["temperature_2m"][0], 50)

    def test_warmth_bands(self):
        self.assertEqual(weather.warmth_range(20), (4, 5))
        self.assertEqual(weather.warmth_range(45), (3, 5))
        self.assertEqual(weather.warmth_range(55), (3, 4))
        self.assertEqual(weather.warmth_range(72), (1, 2))
        self.assertEqual(weather.warmth_range(95), (1, 1))


if __name__ == "__main__":
    unittest.main()

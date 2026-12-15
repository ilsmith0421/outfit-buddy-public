"""Weather for outfit picks.

Fetches today's forecast from Open-Meteo (no key) for the hours the user is out, and turns it into
advice for the picker: a warmth target range on the items' 1-5 warmth scale, long sleeves,
whether shorts are allowed, a rain flag and a layer hint. Fahrenheit and mph throughout.

The location lives in the data dir's settings.json (never in git, it is a home address):

    {"latitude": 40.0, "longitude": -75.0, "out_hours": [8, 20]}

Set it during setup with `python3 -m outfit_buddy.weather --data DIR --set-location LAT LON`.
With no location, no network, or a bad reply, get_weather() returns {"available": False, ...}
("no weather") and the picker goes on without it.
"""

import argparse
import http.client
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime

API_URL = "https://api.open-meteo.com/v1/forecast"
DEFAULT_DATA_DIR = os.path.expanduser("~/.local/share/outfit-buddy")
SETTINGS_FILE = "settings.json"
CACHE_FILE = "weather-cache.json"
CACHE_SECONDS = 30 * 60
FETCH_TIMEOUT = 10
DEFAULT_OUT_HOURS = (8, 20)  # 8:00 to 20:00, both hours included

HOURLY = ("temperature_2m", "apparent_temperature", "precipitation_probability",
          "precipitation", "wind_speed_10m", "wind_gusts_10m")

# Feels-like day temperature (F) -> warmth range on the items' 1-5 scale. First band whose
# upper limit is above the temperature wins.
WARMTH_BANDS = (
    (40, (4, 5)),
    (50, (3, 5)),
    (60, (3, 4)),
    (70, (2, 3)),
    (78, (1, 2)),
    (float("inf"), (1, 1)),
)
LONG_SLEEVES_BELOW = 60   # feels-like day temperature
SHORTS_FROM = 78          # feels-like day temperature
SHORTS_HIGH = 82          # or a hot afternoon (feels-like high) ...
SHORTS_HIGH_AVERAGE = 70  # ... on a day that is not cool on average
RAIN_CHANCE = 40          # percent, any hour out
RAIN_AMOUNT = 0.05        # inches over the hours out (Open-Meteo precipitation)
LAYER_SWING = 20          # degrees between the day's high and low
WINDY = 20                # mph sustained, any hour out
NO_SHORTS_VIBES = ("church",)


# ---- settings -------------------------------------------------------------------------------

def load_settings(data_dir=None):
    path = os.path.join(data_dir or DEFAULT_DATA_DIR, SETTINGS_FILE)
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_location(data_dir, latitude, longitude, out_hours=None):
    """Store the location (and optionally the hours out) in the data dir's settings file,
    keeping any other settings already there."""
    data_dir = data_dir or DEFAULT_DATA_DIR
    latitude, longitude = float(latitude), float(longitude)
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("latitude must be -90..90 and longitude -180..180")
    settings = load_settings(data_dir)
    settings["latitude"] = latitude
    settings["longitude"] = longitude
    if out_hours is not None:
        settings["out_hours"] = list(_check_hours(out_hours))
    os.makedirs(data_dir, exist_ok=True)
    path = os.path.join(data_dir, SETTINGS_FILE)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(settings, f, indent=2)
    os.replace(tmp, path)
    return settings


def _check_hours(hours):
    start, end = int(hours[0]), int(hours[1])
    if not (0 <= start <= end <= 23):
        raise ValueError("out hours must be two hours 0-23, start <= end")
    return start, end


def _location(settings):
    try:
        lat, lon = float(settings["latitude"]), float(settings["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
    return lat, lon


def _out_hours(settings):
    try:
        return _check_hours(settings["out_hours"])
    except (KeyError, TypeError, ValueError, IndexError):
        return DEFAULT_OUT_HOURS


# ---- fetching -------------------------------------------------------------------------------

def forecast_url(latitude, longitude):
    query = {
        "latitude": "%.4f" % latitude,
        "longitude": "%.4f" % longitude,
        "hourly": ",".join(HOURLY),
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "auto",
        "forecast_days": "1",
    }
    return API_URL + "?" + urllib.parse.urlencode(query)


def fetch_forecast(latitude, longitude, timeout=FETCH_TIMEOUT):
    """Raw Open-Meteo JSON for today. Raises OSError/ValueError when offline or on a bad reply."""
    with urllib.request.urlopen(forecast_url(latitude, longitude), timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not isinstance(data, dict) or "hourly" not in data:
        raise ValueError("Open-Meteo reply has no hourly forecast")
    return data


# ---- turning a forecast into advice -----------------------------------------------------------

def summarize(raw, out_hours=DEFAULT_OUT_HOURS, day=None):
    """High, low, feels-like, rain chance and wind for the hours out on `day` (a date; the
    forecast's first day if None). Raises ValueError if the forecast has none of those hours."""
    hourly = raw.get("hourly") or {}
    times = hourly.get("time") or []
    start, end = out_hours
    picked = []
    for i, stamp in enumerate(times):
        try:
            when = datetime.fromisoformat(stamp)
        except (TypeError, ValueError):
            continue
        if day is None:
            day = when.date()
        if when.date() == day and start <= when.hour <= end:
            picked.append(i)
    if not picked:
        raise ValueError("forecast has no hours between %d:00 and %d:00" % (start, end))

    def values(key):
        column = hourly.get(key) or []
        return [column[i] for i in picked if i < len(column) and column[i] is not None]

    temps = values("temperature_2m")
    feels = values("apparent_temperature") or temps
    if not temps:
        raise ValueError("forecast has no temperatures")
    rain = values("precipitation_probability")
    amount = values("precipitation")
    wind = values("wind_speed_10m")
    gusts = values("wind_gusts_10m")
    return {
        "date": day.isoformat(),
        "hours": "%d:00-%d:00" % (start, end),
        "high": round(max(temps)),
        "low": round(min(temps)),
        "feels_like_high": round(max(feels)),
        "feels_like_low": round(min(feels)),
        "feels_like": round(sum(feels) / len(feels)),
        "rain_chance": round(max(rain)) if rain else 0,
        "rain_inches": round(sum(amount), 2) if amount else 0.0,
        "wind_mph": round(max(wind)) if wind else 0,
        "gust_mph": round(max(gusts)) if gusts else 0,
    }


def warmth_range(feels_like):
    for upper, band in WARMTH_BANDS:
        if feels_like < upper:
            return band
    return WARMTH_BANDS[-1][1]


def advise(summary, vibe=None):
    """Advice for the picker from a summarize() result."""
    feels = summary["feels_like"]
    low, high = warmth_range(feels)
    church = any(word in (vibe or "").lower() for word in NO_SHORTS_VIBES)
    rain = summary["rain_chance"] >= RAIN_CHANCE or summary.get("rain_inches", 0) >= RAIN_AMOUNT
    layer = summary["high"] - summary["low"] >= LAYER_SWING
    windy = summary["wind_mph"] >= WINDY
    hot = feels >= SHORTS_FROM or (summary["feels_like_high"] >= SHORTS_HIGH
                                   and feels >= SHORTS_HIGH_AVERAGE)
    shorts_ok = hot and not church
    long_sleeves = feels < LONG_SLEEVES_BELOW

    notes = ["Feels like %d°F (%d-%d°F, %s): warmth %d-%d." % (
        feels, summary["feels_like_low"], summary["feels_like_high"], summary["hours"], low, high)]
    if long_sleeves:
        notes.append("Long sleeves.")
    if shorts_ok:
        notes.append("Shorts are fine.")
    elif hot and church:
        notes.append("Hot, but no shorts for church.")
    if rain:
        notes.append("Rain likely (%d%%): no shoes tagged not-for-rain." % summary["rain_chance"])
    if layer:
        notes.append("Big swing (%d-%d°F): add a layer that comes off." % (
            summary["low"], summary["high"]))
    if windy:
        notes.append("Windy (%d mph)." % summary["wind_mph"])

    return {
        "warmth": [low, high],
        "long_sleeves": long_sleeves,
        "shorts_ok": shorts_ok,
        "rain": rain,
        "layer": layer,
        "windy": windy,
        "notes": notes,
    }


def no_weather(reason):
    return {"available": False, "reason": reason, "notes": ["No weather today (%s)." % reason]}


# ---- cache and the one call the server uses -----------------------------------------------------

def _read_cache(data_dir, location, now):
    try:
        with open(os.path.join(data_dir, CACHE_FILE)) as f:
            cache = json.load(f)
        if (now - float(cache["fetched_at"]) < CACHE_SECONDS and now >= float(cache["fetched_at"])
                and cache["location"] == list(location) and cache["day"] == _local_day(now)):
            return cache["raw"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def _local_day(now):
    # A forecast fetched before midnight is yesterday's: the cache never crosses a day.
    return time.strftime("%Y-%m-%d", time.localtime(now))


def _write_cache(data_dir, location, now, raw):
    try:
        os.makedirs(data_dir, exist_ok=True)
        path = os.path.join(data_dir, CACHE_FILE)
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"fetched_at": now, "day": _local_day(now), "location": list(location),
                       "raw": raw}, f)
        os.replace(tmp, path)
    except OSError:
        pass  # a cache that cannot be written only costs another fetch


def get_weather(data_dir=None, vibe=None, now=None, fetch=fetch_forecast, today=None):
    """Today's weather advice for the picker, or no_weather() when there is none.

    `fetch(lat, lon)` returns raw Open-Meteo JSON (tests pass a stand-in); `now` is epoch
    seconds for the 30-minute cache; `today` picks the forecast day (default: the
    forecast's own first day, which is today in the location's time zone)."""
    data_dir = data_dir or DEFAULT_DATA_DIR
    now = time.time() if now is None else now
    settings = load_settings(data_dir)
    location = _location(settings)
    if location is None:
        return no_weather("no location set")
    raw = _read_cache(data_dir, location, now)
    fresh = raw is None
    if fresh:
        try:
            raw = fetch(*location)
        except (OSError, ValueError, http.client.HTTPException) as e:
            return no_weather("offline: %s" % (e.__class__.__name__,))
    try:
        summary = summarize(raw, _out_hours(settings), today)
    except (ValueError, TypeError, AttributeError, KeyError) as e:
        return no_weather("bad forecast: %s" % e)
    if fresh:
        _write_cache(data_dir, location, now, raw)  # only a forecast that could be read
    result = {"available": True}
    result.update(summary)
    result.update(advise(summary, vibe))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m outfit_buddy.weather",
                                     description="Show today's weather advice, or set the location.")
    parser.add_argument("--data", default=DEFAULT_DATA_DIR, help="data dir (holds settings.json)")
    parser.add_argument("--set-location", nargs=2, type=float, metavar=("LAT", "LON"))
    parser.add_argument("--out-hours", nargs=2, type=int, metavar=("START", "END"),
                        help="hours out, e.g. 8 20")
    parser.add_argument("--vibe")
    args = parser.parse_args(argv)
    if args.set_location:
        save_location(args.data, args.set_location[0], args.set_location[1], args.out_hours)
        print("Location saved in %s" % os.path.join(args.data, SETTINGS_FILE))
        return 0
    if args.out_hours:
        settings = load_settings(args.data)
        if _location(settings) is None:
            parser.error("set a location first with --set-location LAT LON")
        save_location(args.data, settings["latitude"], settings["longitude"], args.out_hours)
    print(json.dumps(get_weather(args.data, vibe=args.vibe), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

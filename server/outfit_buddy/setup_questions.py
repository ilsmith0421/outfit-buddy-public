"""Setup's optional questions: your town (for the weather) and who the picks are for (age and style).

    python3 -m outfit_buddy.setup_questions --data DIR

Every answer can be left blank. Run it again any time to change them.
"""

import argparse
import json
import os
import urllib.parse
import urllib.request

from . import db, weather

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"


def find_town(name):
    """(label, latitude, longitude) of the best match for a town name, or None."""
    url = GEOCODE_URL + "?" + urllib.parse.urlencode({"name": name, "count": 1, "format": "json"})
    with urllib.request.urlopen(url, timeout=10) as resp:
        results = json.load(resp).get("results") or []
    if not results:
        return None
    r = results[0]
    label = ", ".join(x for x in (r.get("name"), r.get("admin1"), r.get("country")) if x)
    return label, r["latitude"], r["longitude"]


def ask(question):
    try:
        return input(question).strip()
    except EOFError:
        return ""


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m outfit_buddy.setup_questions")
    parser.add_argument("--data", default=weather.DEFAULT_DATA_DIR)
    args = parser.parse_args(argv)
    data = os.path.abspath(os.path.expanduser(args.data))
    os.makedirs(data, exist_ok=True)

    have = weather.load_settings(data)
    town = ask("Your town, for the weather (blank to %s): " % ("keep it" if "latitude" in have else "skip"))
    if town:
        try:
            found = find_town(town)
        except OSError as e:
            found = None
            print("  Could not look it up (%s). Set it later: python3 -m outfit_buddy.weather --set-location LAT LON" % e)
        if found:
            weather.save_location(data, found[1], found[2])
            print("  Weather for %s." % found[0])
        elif found is None and town:
            print("  No town called %r found; skipped." % town)

    closet = db.Closet(data)
    try:
        profile = {}
        born = ask("Birth year, so picks suit your age (blank to skip): ")
        if born:
            if born.isdigit() and len(born) == 4:
                profile["born"] = born + "-01"
            else:
                print("  Not a year; skipped.")
        style = ask("Style: men's, women's or either (m / w / blank for either): ").lower()
        if style:
            profile["gender"] = {"m": "male", "w": "female"}.get(style[:1], "other")
        if profile:
            try:
                closet.update_settings({"profile": profile})
                print("  Saved.")
            except db.Invalid as e:
                print("  Not saved: %s" % e)
    finally:
        closet.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

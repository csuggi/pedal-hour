"""Make synthetic Open-Meteo-shaped weather for offline testing.

    python sample/make_sample.py winter   -> sample/winter.json
    python sample/make_sample.py summer   -> sample/summer.json
    python sample/make_sample.py week     -> sample/week.json (winter today + 7 varied days, for the Reel)
"""
import json
import math
import sys
from datetime import date, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def scenario(name, p, day_offset, hr):
    north = p["lat"] > 49.32           # North Shore gets more rain
    high = p["lat"] > 49.36            # Cypress: colder
    if name == "winter":
        # rain overnight easing ~7-8am, sunny breaks midday, showers back at 6pm
        rain = 0.0
        if day_offset == -1 and hr >= 15:
            rain = 1.2
        if day_offset == 0 and hr < 7:
            rain = 0.8 if hr < 5 else 0.3
        if day_offset == 0 and high and hr in (7, 8):
            rain = 0.4
        if day_offset == 0 and hr >= 18:
            rain = 0.6
        if north:
            rain *= 1.4
        sun = max(0.0, math.sin(math.pi * (hr - 8) / 8.5)) * 280 if 8 <= hr <= 16 else 0
        if day_offset != 0 or hr >= 17:
            sun *= 0.25
        if day_offset == 0 and 9 <= hr <= 15:
            sun *= 0.9
        temp = 5 + 3.5 * max(0.0, math.sin(math.pi * (hr - 8) / 10)) - (4.5 if high else 0)
        rh = 96 if rain > 0 else (80 - 15 * sun / 280)
        wind = 18 - hr * 0.4 if day_offset == 0 else 20
        gust = wind * 1.8
        wdir = 135 if hr < 10 else 260
        uv = round(sun / 280 * 1.2, 1)
        prob = 90 if rain > 0 else (60 if day_offset == 0 and hr >= 16 else 10)
        rise, sset = "07:58", "16:15"
    else:  # summer: dry, hot afternoon, westerly sea breeze
        rain = 0.0
        sun = max(0.0, math.sin(math.pi * (hr - 5.5) / 15.5)) * 880 if 6 <= hr <= 20 else 0
        temp = 17 + 12 * max(0.0, math.sin(math.pi * (hr - 7) / 14)) - (5 if high else 0)
        rh = 75 - 35 * sun / 880
        wind = 8 + (14 if 13 <= hr <= 19 else 0)
        gust = wind * 1.6
        wdir = 270
        uv = round(sun / 880 * 8.2, 1)
        prob = 5
        rise, sset = "05:10", "21:20"
    return dict(precipitation=round(rain, 2), precipitation_probability=prob, temperature_2m=round(temp, 1),
                relative_humidity_2m=round(rh), wind_speed_10m=round(wind, 1), wind_gusts_10m=round(gust, 1),
                wind_direction_10m=wdir, shortwave_radiation=round(sun), uv_index=uv,
                is_day=1 if sun > 0 else 0), rise, sset


WEEK = ["drying", "dry", "wet", "dry_then_rain", "dry", "wet", "drying", "dry"]


def week_day(p, d, hr):
    """Days after today for the 'week' sample: a different winter pattern each day."""
    vals, rise, sset = scenario("winter", p, 0, hr)
    kind = WEEK[d % len(WEEK)]
    rain = {"dry": 0.0, "wet": 0.9, "drying": 0.8 if hr < 7 else 0.0,
            "dry_then_rain": 0.7 if hr >= 14 else 0.0}[kind]
    vals.update(precipitation=rain, precipitation_probability=90 if rain else 15,
                relative_humidity_2m=96 if rain else 78)
    if kind == "dry":
        vals["shortwave_radiation"] = round(vals["shortwave_radiation"] * 1.3)
    return vals, rise, sset


def main(name="winter"):
    cfg = yaml.safe_load((ROOT / "routes.yaml").read_text())
    today = date.today()
    out = {}
    for r in cfg["routes"]:
        for i, p in enumerate(r["points"]):
            series = {"time": []}
            rise = sset = None
            series["sun"] = {}
            for d in ((-2, -1, 0) + tuple(range(1, 8)) if name == "week" else (-2, -1, 0)):
                day = today + timedelta(days=d)
                for hr in range(24):
                    if d > 0:
                        vals, rise, sset = week_day(p, d, hr)
                    else:
                        vals, rise, sset = scenario("winter" if name == "week" else name, p, d, hr)
                    series["time"].append(f"{day.isoformat()}T{hr:02d}:00")
                    for k, v in vals.items():
                        series.setdefault(k, []).append(v)
                series["sun"][day.isoformat()] = (f"{day.isoformat()}T{rise}", f"{day.isoformat()}T{sset}")
            series["sunrise"] = f"{today.isoformat()}T{rise if name != 'week' else '07:58'}"
            series["sunset"] = f"{today.isoformat()}T{sset if name != 'week' else '16:15'}"
            out[f"{r['id']}:{i}"] = series
    path = ROOT / "sample" / f"{name}.json"
    path.write_text(json.dumps(out))
    print(path)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "winter")

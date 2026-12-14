"""Daily Pedal Hour post.

    python main.py --sample winter          # offline test with synthetic weather
    python main.py                          # live weather, render slides + caption only
    python main.py --story                  # 1pm Story: fresh forecast for the afternoon and evening
    python main.py --update                 # 1pm carousel that replaces the morning post
    python main.py --commute                # 6:37am Story: ride in / ride home at a glance
    python main.py --reel                   # Sunday-evening Reel: the week ahead

Posting is a separate step (publish.py) because the slides first have to be
uploaded somewhere public; the GitHub workflow does both.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from ridecast import caption, model, slides, weather

ROOT = Path(__file__).resolve().parent


def log_forecast(path: Path, day: date, forecasts) -> None:
    """Append today's forecast so you can later compare it with what riders report."""
    new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["date", "route", "hour", "status", "water_mm", "rain_mm", "rain_prob", "temp_c",
                        "wind_kmh", "score", "actual_status_reported"])
        for fc in forecasts:
            for h in fc.hours:
                w.writerow([day.isoformat(), fc.route["id"], h.hour, h.status, f"{h.water_mm:.3f}",
                            f"{h.rain_mm:.2f}", f"{h.rain_prob:.0f}", f"{h.temp:.1f}", f"{h.wind:.0f}",
                            h.score, ""])


def morning_forecast(path: Path, day: date) -> dict:
    """This morning's statuses from the forecast log: {(route_id, hour): status}."""
    if not path.exists():
        return {}
    out = {}
    with path.open() as fh:
        for row in csv.DictReader(fh):
            if row["date"] == day.isoformat():
                out[(row["route"], int(row["hour"]))] = row["status"]  # last run of the day wins
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", help="use sample/<name>.json instead of live weather")
    ap.add_argument("--out", help="output folder (default build/<date>)")
    ap.add_argument("--no-log", action="store_true", help="don't append to data/forecast_log.csv")
    ap.add_argument("--story", action="store_true", help="render the 1pm afternoon-update Story instead")
    ap.add_argument("--commute", action="store_true", help="render the morning commute Story instead")
    ap.add_argument("--update", action="store_true", help="render the 1pm update carousel instead")
    ap.add_argument("--reel", action="store_true", help="render the weekly Reel instead")
    ap.add_argument("--date", help="pretend today is YYYY-MM-DD (testing)")
    args = ap.parse_args()

    config = yaml.safe_load((ROOT / "routes.yaml").read_text())
    tz = ZoneInfo(config.get("timezone", "America/Vancouver"))
    day = date.fromisoformat(args.date) if args.date else datetime.now(tz).date()

    if args.sample:
        wx = weather.load(ROOT / "sample" / f"{args.sample}.json")
    else:
        wx = weather.fetch(config, api_key=os.environ.get("OPEN_METEO_API_KEY") or None,
                           forecast_days=8 if args.reel else 1)

    if args.reel:
        from ridecast import reel
        out = Path(args.out) if args.out else ROOT / "build" / f"{day.isoformat()}-reel"
        path = reel.render(config, wx, day, out)
        print(f"Rendered {path}")
        return 0

    if args.update:
        forecasts = model.forecast_all(config, wx, day_start=config.get("story_start_hour", 13),
                                       uncertain_from=99)
        out = Path(args.out) if args.out else ROOT / "build" / f"{day.isoformat()}-update"
        paths = slides.render_all(config, forecasts, day, out, afternoon=True)
        (out / "caption.txt").write_text(caption.build(config, forecasts, day, afternoon=True))
        changed, why = model.changed_since_morning(morning_forecast(ROOT / "data" / "forecast_log.csv", day),
                                                   forecasts, config, day)
        (out / "changed.json").write_text(json.dumps({"changed": changed, "reason": why}))
        print(f"Changed since morning: {changed} ({why})")
        print(f"Rendered {len(paths)} update slides to {out}")
        print(model.headline(forecasts, afternoon=True))
        return 0

    if args.commute:
        forecasts = model.forecast_all(config, wx)
        out = Path(args.out) if args.out else ROOT / "build" / f"{day.isoformat()}-commute"
        path = slides.render_commute_story(config, forecasts, day, out)
        print(f"Rendered {path}")
        print(model.commute_headline(model.commute(config, forecasts, day)))
        return 0

    if args.story:
        # Fresh forecast covering the rest of the day; nothing is far ahead, so no hatching.
        forecasts = model.forecast_all(config, wx, day_start=config.get("story_start_hour", 13),
                                       uncertain_from=99)
        out = Path(args.out) if args.out else ROOT / "build" / f"{day.isoformat()}-story"
        path = slides.render_story(config, forecasts, day, out)
        print(f"Rendered {path}")
        print(model.headline(forecasts, afternoon=True))
        return 0

    forecasts = model.forecast_all(config, wx)
    out = Path(args.out) if args.out else ROOT / "build" / day.isoformat()
    paths = slides.render_all(config, forecasts, day, out)
    text = caption.build(config, forecasts, day)
    (out / "caption.txt").write_text(text)
    (out / "forecast.json").write_text(json.dumps([
        {"route": fc.route["id"], "summary": fc.summary, "best_window": fc.best_window,
         "lagging_point": fc.lagging_point,
         "hours": [h.__dict__ for h in fc.hours]} for fc in forecasts], indent=1))
    if not args.no_log and not args.sample:
        log_forecast(ROOT / "data" / "forecast_log.csv", day, forecasts)

    print(f"Rendered {len(paths)} slides to {out}")
    print(model.headline(forecasts))

    return 0


if __name__ == "__main__":
    sys.exit(main())

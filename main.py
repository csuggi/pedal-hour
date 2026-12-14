"""Daily Pedal Hour post.

    python main.py --sample winter          # offline test with synthetic weather
    python main.py                          # live weather, render slides + caption only
    python main.py --story                  # 1pm Story: fresh forecast for the afternoon and evening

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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", help="use sample/<name>.json instead of live weather")
    ap.add_argument("--out", help="output folder (default build/<date>)")
    ap.add_argument("--no-log", action="store_true", help="don't append to data/forecast_log.csv")
    ap.add_argument("--story", action="store_true", help="render the 1pm afternoon-update Story instead")
    args = ap.parse_args()

    config = yaml.safe_load((ROOT / "routes.yaml").read_text())
    tz = ZoneInfo(config.get("timezone", "America/Vancouver"))
    day = datetime.now(tz).date()

    if args.sample:
        wx = weather.load(ROOT / "sample" / f"{args.sample}.json")
    else:
        wx = weather.fetch(config, api_key=os.environ.get("OPEN_METEO_API_KEY") or None)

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

"""How different are the 8 routes, really? Rerun the model on past days and measure it.

    python tools/backtest.py --days 90                 # live: Open-Meteo historical forecasts
    python tools/backtest.py --sample week             # offline check with sample data

Uses Open-Meteo's historical *forecast* archive (what the forecast said at the
time, not what happened), so it shows what the account would have posted.

Writes data/backtest.md (summary) and data/backtest_days.csv (one row per day).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ridecast import model, weather  # noqa: E402

HIST_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
SEV = {s: i for i, s in enumerate(model.STATUSES)}


def fetch_history(config: dict, start: date, end: date) -> dict:
    pts = weather.all_points(config)
    params = {
        "latitude": ",".join(f"{p['lat']:.4f}" for p in pts),
        "longitude": ",".join(f"{p['lon']:.4f}" for p in pts),
        "hourly": ",".join(weather.HOURLY_VARS),
        "daily": "sunrise,sunset",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "timezone": config.get("timezone", "America/Vancouver"),
        "wind_speed_unit": "kmh",
    }
    key = os.environ.get("OPEN_METEO_API_KEY")
    url = HIST_URL
    if key:
        url = "https://customer-historical-forecast-api.open-meteo.com/v1/forecast"
        params["apikey"] = key
    for attempt in range(5):
        try:
            r = requests.get(url, params=params, timeout=120)
            r.raise_for_status()
            data = r.json()
            break
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(10 * (attempt + 1))
    else:
        raise RuntimeError(f"Open-Meteo request failed: {err}")
    if isinstance(data, dict):
        data = [data]
    out = {}
    for p, loc in zip(pts, data):
        h, dly = loc["hourly"], loc["daily"]
        out[p["key"]] = {
            **{k: h.get(k) or [None] * len(h["time"]) for k in ["time", *weather.HOURLY_VARS]},
            "sunrise": dly["sunrise"][-1], "sunset": dly["sunset"][-1],
            "sun": {r[:10]: (r, s) for r, s in zip(dly["sunrise"], dly["sunset"])},
        }
    return out


def day_stats(config: dict, wx: dict, d: date) -> dict | None:
    fcs = model.forecast_all(config, wx, day=d.isoformat(), uncertain_from=99)
    if not fcs[0].hours:
        return None
    n = len(fcs[0].hours)
    differ_hours = 0
    score_spread = 0
    rideable_split_hours = 0   # some routes dry/damp while others wet/rain
    outliers = Counter()       # route-hours that differ from the majority status
    for k in range(n):
        sts = [f.hours[k].status for f in fcs]
        if len(set(sts)) > 1:
            differ_hours += 1
            mode = Counter(sts).most_common(1)[0][0]
            for f, s in zip(fcs, sts):
                if s != mode:
                    outliers[f.route["id"]] += 1
        ride = {s in model.RIDEABLE for s in sts}
        if len(ride) > 1:
            rideable_split_hours += 1
        sc = [f.hours[k].score for f in fcs]
        score_spread = max(score_spread, max(sc) - min(sc))
    statuses = {h.status for f in fcs for h in f.hours}
    if statuses <= {"Dry"}:
        kind = "all dry"
    elif statuses <= {"Wet", "Rain"}:
        kind = "all wet"
    else:
        kind = "mixed"
    dry_from = [next((h.hour for h in f.hours if h.status == "Dry"), None) for f in fcs]
    started_wet = [f for f in fcs if f.hours[0].status != "Dry"]
    dried = [x for f, x in zip(fcs, dry_from) if x is not None and f.hours[0].status != "Dry"]
    dry_spread = (max(dried) - min(dried)) if len(dried) >= 2 else 0
    windows = {f.best_window for f in fcs}
    wins = model.commute(config, fcs, d)
    commute_split = [len({w.route_status[f.route["id"]] in model.RIDEABLE for f in fcs}) > 1 for w in wins]
    return {
        "date": d.isoformat(), "weekday": d.strftime("%a"), "kind": kind, "hours": n,
        "status_differ_hours": differ_hours, "rideable_split_hours": rideable_split_hours,
        "max_score_spread": score_spread, "routes_drying": len(dried), "routes_started_wet": len(started_wet),
        "dry_from_spread_h": dry_spread, "distinct_best_windows": len(windows),
        "am_window_split": int(commute_split[0]), "pm_window_split": int(commute_split[1]),
        "outliers": dict(outliers),
    }


def pct(a, b):
    return f"{(100 * a / b):.0f}%" if b else "n/a"


def report(rows: list[dict], config: dict) -> str:
    n = len(rows)
    names = {r["id"]: r["name"] for r in config["routes"]}
    kinds = Counter(r["kind"] for r in rows)
    any_diff = sum(r["status_differ_hours"] > 0 for r in rows)
    big_diff = sum(r["status_differ_hours"] >= 3 for r in rows)
    ride_split = sum(r["rideable_split_hours"] >= 2 for r in rows)
    dry_spread2 = sum(r["dry_from_spread_h"] >= 2 for r in rows)
    am = sum(r["am_window_split"] for r in rows)
    pm = sum(r["pm_window_split"] for r in rows)
    multi_win = sum(r["distinct_best_windows"] > 1 for r in rows)
    spreads = sorted(r["max_score_spread"] for r in rows)
    out = Counter()
    for r in rows:
        out.update(r["outliers"])
    lines = [
        "# How different are the routes? Backtest",
        "",
        f"{n} days, {rows[0]['date']} to {rows[-1]['date']}, using the forecast as it was issued each day.",
        "",
        "## Day types",
        "",
        f"- All routes dry all day: {kinds['all dry']} days ({pct(kinds['all dry'], n)})",
        f"- All routes wet or raining all day: {kinds['all wet']} days ({pct(kinds['all wet'], n)})",
        f"- Mixed (some dry or damp hours somewhere): {kinds['mixed']} days ({pct(kinds['mixed'], n)})",
        "",
        "## How often routes disagree",
        "",
        f"- Routes show different statuses in at least one hour: {any_diff} days ({pct(any_diff, n)})",
        f"- ...for 3 or more hours: {big_diff} days ({pct(big_diff, n)})",
        f"- Some routes rideable (dry/damp) while others wet/rain, 2+ hours: {ride_split} days ({pct(ride_split, n)})",
        f"- After rain, first and last route to dry are 2+ hours apart: {dry_spread2} days ({pct(dry_spread2, n)})",
        f"- Routes have different best windows: {multi_win} days ({pct(multi_win, n)})",
        f"- Ride-in answer (rideable or not) differs between routes: {am} days ({pct(am, n)})",
        f"- Ride-home answer differs between routes: {pm} days ({pct(pm, n)})",
        f"- Biggest score gap between routes in any hour: median {spreads[n // 2]}, "
        f"90th percentile {spreads[int(n * 0.9)]}",
        "",
        "## Which routes break from the pack most (route-hours unlike the majority)",
        "",
    ]
    for rid, c in out.most_common():
        lines.append(f"- {names.get(rid, rid)}: {c}")
    if not out:
        lines.append("- none")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--sample", help="use sample/<name>.json instead (offline check)")
    ap.add_argument("--out", default=str(ROOT / "data"))
    args = ap.parse_args()
    config = yaml.safe_load((ROOT / "routes.yaml").read_text())

    if args.sample:
        wx = json.loads((ROOT / "sample" / f"{args.sample}.json").read_text())
        times = next(iter(wx.values()))["time"]
        all_days = sorted({t[:10] for t in times})
        days = [date.fromisoformat(x) for x in all_days[2:]]
    else:
        end = date.today() - timedelta(days=1)
        start = end - timedelta(days=args.days + 1)   # 2 days of run-up for wet roads
        wx = fetch_history(config, start, end)
        days = [start + timedelta(days=i) for i in range(2, (end - start).days + 1)]

    rows = [r for d in days if (r := day_stats(config, wx, d))]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    text = report(rows, config)
    (out / "backtest.md").write_text(text)
    with (out / "backtest_days.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=[k for k in rows[0] if k != "outliers"] + ["outliers"])
        w.writeheader()
        for r in rows:
            w.writerow({**r, "outliers": json.dumps(r["outliers"])})
    print(text)
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        Path(summ).write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

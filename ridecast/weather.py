"""Fetch hourly weather for every route point from Open-Meteo (one request)."""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

HOURLY_VARS = [
    "precipitation",
    "precipitation_probability",
    "temperature_2m",
    "relative_humidity_2m",
    "wind_speed_10m",
    "wind_gusts_10m",
    "wind_direction_10m",
    "shortwave_radiation",
    "uv_index",
    "is_day",
]


def all_points(config: dict) -> list[dict]:
    pts = []
    for route in config["routes"]:
        for i, p in enumerate(route["points"]):
            pts.append({**p, "key": f"{route['id']}:{i}"})
    return pts


def fetch(config: dict, past_days: int = 2, api_key: str | None = None, forecast_days: int = 1) -> dict:
    """Return {point_key: {"time": [...], var: [...], "sunrise": str, "sunset": str, "sun": {...}}}.

    "sunrise"/"sunset" are today's; "sun" maps every date to (sunrise, sunset).
    forecast_days > 1 is used by the weekly Reel.

    past_days gives the drying model a run-up: water left on the road from
    yesterday's rain is part of today's answer.
    """
    pts = all_points(config)
    params = {
        "latitude": ",".join(f"{p['lat']:.4f}" for p in pts),
        "longitude": ",".join(f"{p['lon']:.4f}" for p in pts),
        "hourly": ",".join(HOURLY_VARS),
        "daily": "sunrise,sunset",
        "past_days": past_days,
        "forecast_days": forecast_days,
        "timezone": config.get("timezone", "America/Vancouver"),
        "wind_speed_unit": "kmh",
    }
    url = OPEN_METEO_URL
    if api_key:  # commercial plan
        url = "https://customer-api.open-meteo.com/v1/forecast"
        params["apikey"] = api_key

    last_err = None
    for attempt in range(4):
        try:
            r = requests.get(url, params=params, timeout=30)
            r.raise_for_status()
            data = r.json()
            break
        except Exception as e:  # network blips are common on CI runners
            last_err = e
            time.sleep(5 * (attempt + 1))
    else:
        raise RuntimeError(f"Open-Meteo request failed: {last_err}")

    if isinstance(data, dict):  # single location comes back as an object
        data = [data]
    out = {}
    for p, loc in zip(pts, data):
        h = loc["hourly"]
        out[p["key"]] = {
            **{k: h[k] for k in ["time", *HOURLY_VARS]},
            "sunrise": loc["daily"]["sunrise"][past_days],
            "sunset": loc["daily"]["sunset"][past_days],
            "sun": {r[:10]: (r, st) for r, st in zip(loc["daily"]["sunrise"], loc["daily"]["sunset"])},
        }
    return out


def load(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def save(weather: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps(weather))

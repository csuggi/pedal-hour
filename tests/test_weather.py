"""Offline test: parse an Open-Meteo multi-location response and run the model on it."""
import json
import sys
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ridecast import model, weather  # noqa: E402


def test_fetch_parses_multi_location():
    cfg = yaml.safe_load((ROOT / "routes.yaml").read_text())
    sample = json.loads((ROOT / "sample" / "winter.json").read_text())
    payload = []
    for p in weather.all_points(cfg):
        s = sample[p["key"]]
        payload.append({"hourly": {k: s[k] for k in ["time", *weather.HOURLY_VARS]},
                        "daily": {"sunrise": ["x", "y", s["sunrise"]], "sunset": ["x", "y", s["sunset"]]}})
    # past hours come back with null rain probability: make sure that's handled
    payload[0]["hourly"]["precipitation_probability"][0] = None

    class R:
        def raise_for_status(self): pass
        def json(self): return payload

    seen = {}
    def fake_get(url, params=None, timeout=None):
        seen.update(params)
        return R()

    with mock.patch.object(weather.requests, "get", fake_get):
        wx = weather.fetch(cfg)
    n = len(weather.all_points(cfg))
    assert len(seen["latitude"].split(",")) == n and len(wx) == n
    fcs = model.forecast_all(cfg, wx)
    assert len(fcs) == len(cfg["routes"]) and all(len(f.hours) == cfg["day_end_hour"] - cfg["day_start_hour"] for f in fcs)


if __name__ == "__main__":
    test_fetch_parses_multi_location()
    print("ok")

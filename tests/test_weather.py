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


def test_commute_windows_and_headline():
    from datetime import date
    cfg = yaml.safe_load((ROOT / "routes.yaml").read_text())
    wx = json.loads((ROOT / "sample" / "winter.json").read_text())
    fcs = model.forecast_all(cfg, wx)
    mon, sat = date(2026, 12, 14), date(2026, 12, 19)
    wd = model.commute(cfg, fcs, mon)
    assert [w.label for w in wd] == ["Ride in", "Ride home"] and wd[0].hours_text == "7\u20139am"
    assert wd[1].uncertain and not wd[0].uncertain      # 4-6pm is past uncertain_from_hour
    assert set(wd[0].route_status) == {r["id"] for r in cfg["routes"]}
    assert [w.label for w in model.commute(cfg, fcs, sat)] == ["Morning", "Afternoon"]
    h = model.commute_headline(wd)
    assert "ride in" in h and "ride home" in h


def test_changed_since_morning():
    from datetime import date
    cfg = yaml.safe_load((ROOT / "routes.yaml").read_text())
    wx = json.loads((ROOT / "sample" / "winter.json").read_text())
    mon = date(2026, 12, 14)
    fcs = model.forecast_all(cfg, wx, day_start=13, uncertain_from=99)
    same = {(f.route["id"], h.hour): h.status for f in fcs for h in f.hours}
    assert model.changed_since_morning(same, fcs, cfg, mon)[0] is False
    # dry -> damp everywhere is a small move: not a change
    damp = {k: ("Damp" if v == "Dry" else v) for k, v in same.items()}
    assert model.changed_since_morning(damp, fcs, cfg, mon)[0] is False
    # the morning said rain for the ride home, now it's dry: a change
    wet_home = {k: ("Rain" if 16 <= k[1] < 18 else v) for k, v in same.items()}
    changed, why = model.changed_since_morning(wet_home, fcs, cfg, mon)
    assert changed and "ride home" in why
    assert model.changed_since_morning({}, fcs, cfg, mon)[0] is True
    assert model.replace_mode({"replace_morning_post": True}) == "always"
    assert model.replace_mode({"replace_morning_post": False}) == "never"


def test_routes_agree_and_compact_carousel(tmp_path):
    from datetime import date
    from ridecast import slides
    cfg = yaml.safe_load((ROOT / "routes.yaml").read_text())
    mon = date(2026, 12, 14)
    summer = model.forecast_all(cfg, json.loads((ROOT / "sample" / "summer.json").read_text()))
    winter = model.forecast_all(cfg, json.loads((ROOT / "sample" / "winter.json").read_text()))
    assert model.routes_agree(summer) and model.contrast_line(summer) is None
    assert not model.routes_agree(winter)
    line = model.contrast_line(winter)
    assert line and "dry by" in line
    assert len(slides.render_all(cfg, summer, mon, tmp_path / "s")) == 3     # cover, all routes, how it works
    assert len(slides.render_all(cfg, winter, mon, tmp_path / "w")) == len(cfg["routes"]) + 2


def test_week_for_reel():
    from datetime import date
    from ridecast import reel
    cfg = yaml.safe_load((ROOT / "routes.yaml").read_text())
    wx = json.loads((ROOT / "sample" / "week.json").read_text())
    today = date.fromisoformat(next(iter(wx.values()))["sunrise"][:10])
    days = reel.week(cfg, wx, today)
    assert len(days) == 7 and all(len(w) == 2 for _, w in days)
    assert reel.headline(days) and "#pedalhour" in reel.caption(cfg, days)


if __name__ == "__main__":
    test_fetch_parses_multi_location()
    print("ok")

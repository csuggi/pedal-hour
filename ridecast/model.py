"""Road-surface drying model, rideability score and best ride window.

The surface model is a simple water balance per point, per hour:

    water += rain                        (capped: beyond ~1 mm it runs off)
    water -= drying                      (sun + wind/dry-air + tyre traffic)

drying (mm/h) =
    SUN_COEF * sunshine(kW/m2) * (1 - shade)                       radiation
  + AIR_COEF * (0.5 + wind(m/s) * (1 - shelter)) * VPD(kPa)        evaporation into dry, moving air
  all multiplied by (1 + TRAFFIC_COEF * traffic)

Night-time dew is added when the air is saturated. These coefficients are a
starting point: tune them against what you actually see on the road
(data/forecast_log.csv keeps every forecast so you can compare).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime

WATER_CAP_MM = 1.0
SUN_COEF = 0.50
AIR_COEF = 0.08
TRAFFIC_COEF = 0.5
DEW_MM_PER_H = 0.006

# Wetness thresholds (mm of water on the surface)
DAMP_MM = 0.03
WET_MM = 0.20
RAINING_MM_PER_H = 0.25

STATUSES = ["Dry", "Damp", "Wet", "Rain"]  # ordered by severity


def _num(x, default=0.0):
    return default if x is None else float(x)


def vpd_kpa(temp_c: float, rh: float) -> float:
    es = 0.6108 * math.exp(17.27 * temp_c / (temp_c + 237.3))
    return max(0.0, es * (1 - rh / 100.0))


def surface_water(series: dict, point: dict) -> list[float]:
    shade = point.get("shade", 0.0)
    shelter = point.get("shelter", 0.0)
    traffic = point.get("traffic", 0.0)
    w = 0.0
    out = []
    for i in range(len(series["time"])):
        rain = _num(series["precipitation"][i])
        t = _num(series["temperature_2m"][i], 8)
        rh = _num(series["relative_humidity_2m"][i], 85)
        wind_ms = _num(series["wind_speed_10m"][i]) / 3.6
        sw = _num(series["shortwave_radiation"][i])
        vpd = vpd_kpa(t, rh)

        w = min(WATER_CAP_MM, w + rain)
        drying = SUN_COEF * (sw / 1000.0) * (1 - shade)
        drying += AIR_COEF * (0.5 + wind_ms * (1 - shelter)) * vpd
        drying *= 1 + TRAFFIC_COEF * traffic
        if vpd < 0.03 and sw < 20 and rain == 0:  # saturated night air: dew
            drying -= DEW_MM_PER_H * (1 - shelter * 0.5)
        w = min(WATER_CAP_MM, max(0.0, w - drying))
        out.append(w)
    return out


def status_for(water_mm: float, rain_mm: float) -> str:
    if rain_mm >= RAINING_MM_PER_H:
        return "Rain"
    if water_mm >= WET_MM:
        return "Wet"
    if water_mm >= DAMP_MM:
        return "Damp"
    return "Dry"


def compass(deg: float) -> str:
    names = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    return names[int((deg % 360) / 45 + 0.5) % 8]


def ride_score(status: str, rain_prob: float, temp: float, wind: float, gust: float, uv: float) -> int:
    s = 100.0
    s -= {"Dry": 0, "Damp": 18, "Wet": 40, "Rain": 65}[status]
    s -= 0.25 * rain_prob
    if wind > 20:
        s -= (wind - 20) * 1.5
    if gust > 45:
        s -= 10
    if temp < 5:
        s -= (5 - temp) * 4
    if temp > 27:
        s -= (temp - 27) * 4
    if uv >= 7:
        s -= 6
    return int(max(0, min(100, round(s))))


def score_label(score: int) -> str:
    if score >= 80:
        return "Great"
    if score >= 60:
        return "Good"
    if score >= 40:
        return "Meh"
    return "Skip"


def fmt_hour(h: int) -> str:
    if h == 0 or h == 24:
        return "midnight"
    if h == 12:
        return "noon"
    return f"{h % 12}{'am' if h < 12 else 'pm'}"


@dataclass
class HourForecast:
    hour: int
    status: str
    water_mm: float
    rain_mm: float
    rain_prob: float
    temp: float
    wind: float
    gust: float
    wind_dir: float
    uv: float
    daylight: bool
    score: int
    uncertain: bool = False  # far enough ahead that the forecast is shakier


@dataclass
class RouteForecast:
    route: dict
    hours: list[HourForecast]
    best_window: tuple[int, int] | None  # (start_hour, end_hour_exclusive)
    summary: str
    lagging_point: str | None
    point_dry_from: dict = field(default_factory=dict)

    @property
    def temp_range(self):
        t = [h.temp for h in self.hours if h.daylight] or [h.temp for h in self.hours]
        return min(t), max(t)

    @property
    def wind_max(self):
        return max(h.wind for h in self.hours if h.daylight) if any(h.daylight for h in self.hours) else 0

    @property
    def gust_max(self):
        return max((h.gust for h in self.hours if h.daylight), default=0)

    @property
    def wind_dir(self):
        day = [h for h in self.hours if h.daylight] or self.hours
        x = sum(math.sin(math.radians(h.wind_dir)) * h.wind for h in day)
        y = sum(math.cos(math.radians(h.wind_dir)) * h.wind for h in day)
        return compass(math.degrees(math.atan2(x, y)))

    @property
    def uv_max(self):
        return max((h.uv for h in self.hours), default=0)

    @property
    def rain_total(self):
        return sum(h.rain_mm for h in self.hours)


def _best_window(hours: list[HourForecast], min_score: int = 60):
    best, best_val = None, 0.0
    n = len(hours)
    for i in range(n):
        if not hours[i].daylight or hours[i].score < min_score:
            continue
        total = 0
        for j in range(i, n):
            h = hours[j]
            if not h.daylight or h.score < min_score:
                break
            total += h.score
            length = j - i + 1
            val = total * (1 + 0.15 * length)  # prefer longer, still-good windows
            if val > best_val:
                best_val, best = val, (hours[i].hour, hours[j].hour + 1)
    return best


def _summary(hours: list[HourForecast], uncertain_from: int = 99) -> str:
    # Merge Wet+Rain differently: describe Rain explicitly
    segs = []
    for h in hours:
        if segs and segs[-1][0] == h.status:
            segs[-1][2] = h.hour + 1
        else:
            segs.append([h.status, h.hour, h.hour + 1])
    # Fold one-hour blips into neighbours to keep the sentence short
    changed = True
    while changed and len(segs) > 1:
        changed = False
        for k, s in enumerate(segs):
            if s[2] - s[1] == 1 and len(segs) > 1:
                if k < len(segs) - 1:      # fold into the next segment
                    segs[k + 1][1] = s[1]
                else:
                    segs[k - 1][2] = s[2]
                segs.pop(k)
                # merge equal neighbours
                merged = []
                for t in segs:
                    if merged and merged[-1][0] == t[0]:
                        merged[-1][2] = t[2]
                    else:
                        merged.append(t)
                segs = merged
                changed = True
                break
    words = {"Dry": "dry", "Damp": "damp", "Wet": "wet", "Rain": "rain"}
    if len(segs) == 1:
        return f"{words[segs[0][0]].capitalize()} all day"
    segs = segs[:4]
    parts = []
    for k, (st, a, b) in enumerate(segs):
        w = words[st]
        hedge = k > 0 and a >= uncertain_from  # a change forecast far ahead: hedge it
        if k == len(segs) - 1:
            parts.append(f"{w} likely after" if hedge else f"{w} after")
        else:
            parts.append(f"likely {w} until {fmt_hour(b)}" if hedge else f"{w} until {fmt_hour(b)}")
    parts[0] = parts[0].capitalize()
    return ", ".join(parts)


def forecast_route(route: dict, weather: dict, day_start: int, day_end: int,
                   uncertain_from: int = 99, day: str | None = None) -> RouteForecast:
    """day: 'YYYY-MM-DD' to forecast (default today, the date of the 'sunrise' entry)."""
    point_water = {}
    point_series = {}
    for i, p in enumerate(route["points"]):
        key = f"{route['id']}:{i}"
        s = weather[key]
        point_series[i] = s
        point_water[i] = surface_water(s, p)

    s0 = point_series[0]
    day = day or s0["sunrise"][:10]
    idx = [i for i, t in enumerate(s0["time"]) if t.startswith(day)]
    rise, sset = s0.get("sun", {}).get(day, (s0["sunrise"], s0["sunset"]))
    sunrise = datetime.fromisoformat(rise)
    sunset = datetime.fromisoformat(sset)

    hours = []
    for i in idx:
        hr = int(s0["time"][i][11:13])
        if hr < day_start or hr >= day_end:
            continue
        pts = range(len(route["points"]))
        # Route surface = what most of the route looks like (about two-thirds of its
        # points); the slowest section is called out separately on the slide.
        waters = sorted(point_water[p][i] for p in pts)
        water = waters[round(0.67 * (len(waters) - 1))]
        rains = sorted(_num(point_series[p]["precipitation"][i]) for p in pts)
        rain = rains[round(0.67 * (len(rains) - 1))]
        prob = max(_num(point_series[p]["precipitation_probability"][i]) for p in pts)
        temp = sum(_num(point_series[p]["temperature_2m"][i]) for p in pts) / len(pts)
        wind = max(_num(point_series[p]["wind_speed_10m"][i]) for p in pts)
        gust = max(_num(point_series[p]["wind_gusts_10m"][i]) for p in pts)
        wdir = _num(point_series[0]["wind_direction_10m"][i])
        uv = max(_num(point_series[p]["uv_index"][i]) for p in pts)
        t = datetime.fromisoformat(s0["time"][i])
        daylight = sunrise.replace(minute=0) <= t < sunset
        st = status_for(water, rain)
        hours.append(HourForecast(hr, st, water, rain, prob, temp, wind, gust, wdir, uv, daylight,
                                  ride_score(st, prob, temp, wind, gust, uv), hr >= uncertain_from))

    # Which point dries last? (useful note on the slide)
    dry_from = {}
    for p, pt in enumerate(route["points"]):
        dry_from[pt["label"]] = next(
            (int(s0["time"][i][11:13]) for i in idx
             if day_start <= int(s0["time"][i][11:13]) < day_end and point_water[p][i] < DAMP_MM),
            None)
    lagging = None
    vals = [v for v in dry_from.values() if v is not None]
    if vals and len(dry_from) > 1:
        earliest = min(vals)
        def lateness(v):
            return 99 if v is None else v
        worst_label, worst = max(dry_from.items(), key=lambda kv: lateness(kv[1]))
        if lateness(worst) - earliest >= 2:
            lagging = worst_label

    return RouteForecast(route, hours, _best_window(hours), _summary(hours, uncertain_from), lagging, dry_from)


def forecast_all(config: dict, weather: dict, day_start: int | None = None,
                 uncertain_from: int | None = None, day: str | None = None) -> list[RouteForecast]:
    ds = config.get("day_start_hour", 7) if day_start is None else day_start
    de = config.get("day_end_hour", 21)
    uf = config.get("uncertain_from_hour", 99) if uncertain_from is None else uncertain_from
    return [forecast_route(r, weather, ds, de, uf, day) for r in config["routes"]]


# ---------------------------------------------------------------- commute

@dataclass
class Window:
    """One commute window (ride in / ride home), summarised across all routes."""
    label: str          # "Ride in", "Ride home", "Morning", "Afternoon"
    start: int
    end: int            # exclusive
    status: str         # what most routes look like at their worst moment in the window
    route_status: dict  # route id -> status
    rain_prob: float
    temp: float
    wind: float
    gust: float
    uncertain: bool

    @property
    def hours_text(self) -> str:
        a, b = fmt_hour(self.start), fmt_hour(self.end)
        if a[-2:] == b[-2:] and a[-2:] in ("am", "pm"):
            a = a[:-2]  # 7–9am, not 7am–9am
        return f"{a}–{b}"

    @property
    def advice(self) -> str:
        base = {"Dry": "Good to go", "Damp": "Fenders help", "Wet": "Fenders and a rain jacket",
                "Rain": "Full rain gear"}[self.status]
        if self.status == "Dry" and self.rain_prob >= 40:
            base = "Dry so far, pack a shell"
        extra = []
        if self.temp <= 1 and self.status != "Dry":
            extra.append("watch for ice")
        elif self.temp < 6:
            extra.append("gloves")
        if self.gust >= 45:
            extra.append("gusty on the bridges")
        return base + (", " + ", ".join(extra) if extra else "")


def commute_windows(config: dict, day) -> list[tuple[str, int, int]]:
    """Weekdays: ride in and ride home. Weekends: a morning and an afternoon ride."""
    c = config.get("commute", {})
    if day.weekday() < 5:
        a, b = c.get("ride_in", [7, 9]), c.get("ride_home", [16, 18])
        return [("Ride in", a[0], a[1]), ("Ride home", b[0], b[1])]
    a, b = c.get("weekend_morning", [9, 12]), c.get("weekend_afternoon", [13, 17])
    return [("Morning", a[0], a[1]), ("Afternoon", b[0], b[1])]


def window(forecasts: list[RouteForecast], label: str, start: int, end: int) -> Window:
    sev = {s: i for i, s in enumerate(STATUSES)}
    per_route, probs, temps, winds, gusts, unc = {}, [], [], [], [], False
    for fc in forecasts:
        hs = [h for h in fc.hours if start <= h.hour < end] or fc.hours[:1]
        per_route[fc.route["id"]] = max((h.status for h in hs), key=lambda s: sev[s])
        probs += [h.rain_prob for h in hs]
        temps += [h.temp for h in hs]
        winds += [h.wind for h in hs]
        gusts += [h.gust for h in hs]
        unc = unc or any(h.uncertain for h in hs)
    ranked = sorted(per_route.values(), key=lambda s: sev[s])
    status = ranked[len(ranked) // 2]
    return Window(label, start, end, status, per_route, max(probs), sum(temps) / len(temps),
                  max(winds), max(gusts), unc)


def commute(config: dict, forecasts: list[RouteForecast], day) -> list[Window]:
    return [window(forecasts, *w) for w in commute_windows(config, day)]


def commute_headline(wins: list[Window]) -> str:
    a, b = wins
    weekend = a.label == "Morning"
    word = {"Dry": "Dry", "Damp": "Damp", "Wet": "Wet", "Rain": "Rainy"}
    wet = ("Wet", "Rain")
    if a.status == b.status or (a.status in wet and b.status in wet):
        if a.status in wet:
            return "Wet all day. Fenders on." if weekend else "Wet both ways. Fenders on."
        return f"{word[a.status]} all day" if weekend else f"{word[a.status]} ride in and home"
    if weekend:
        return f"{word[a.status]} morning, {word[b.status].lower()} afternoon"
    return f"{word[a.status]} ride in, {word[b.status].lower()} ride home"


def headline(forecasts: list[RouteForecast], afternoon: bool = False) -> tuple[str, str]:
    """Big cover line + smaller sub-line, from the median route.

    afternoon=True words it for the 1pm Story (rest of the day, ride home)."""
    n_hours = len(forecasts[0].hours)
    sev = {s: i for i, s in enumerate(STATUSES)}
    med = []
    for k in range(n_hours):
        vals = sorted(sev[f.hours[k].status] for f in forecasts)
        med.append(vals[len(vals) // 2])
    hours = [h.hour for h in forecasts[0].hours]
    daylight = [h.daylight for h in forecasts[0].hours]
    day_med = [m for m, d in zip(med, daylight) if d] or med

    good = [f for f in forecasts if f.best_window]
    if all(m == 0 for m in day_med):
        main = "Dry for the ride home" if afternoon else "Dry roads all day"
    elif all(m >= 2 for m in day_med):
        main = "Wet rest of the day" if afternoon else "Wet day. Fenders on."
    elif med[0] >= 1 and any(m <= 1 for m in day_med):
        first_ok = next(h for h, m, d in zip(hours, med, daylight) if m <= 1 and d)
        main = ("Rideable now" if afternoon and first_ok == hours[0]
                else f"Roads drying by {fmt_hour(first_ok)}")
    elif med[0] == 0 and any(m >= 2 for m in med):
        first_wet = next(h for h, m in zip(hours, med) if m >= 2)
        main = f"Dry until {fmt_hour(first_wet)}, then rain" if afternoon else f"Dry until {fmt_hour(first_wet)}"
    else:
        main = "Mixed afternoon" if afternoon else "Mixed roads today"

    if good:
        starts = sorted(f.best_window[0] for f in good)
        ends = sorted(f.best_window[1] for f in good)
        a, b = starts[len(starts)//2], ends[len(ends)//2]
        sub = "Good riding all day on most routes" if b - a >= 10 else \
            f"Best window on most routes: {fmt_hour(a)} to {fmt_hour(b)}"
    else:
        sub = "No great riding window today"
    return main, sub


# ---------------------------------------------------------------- did the forecast change?

RIDEABLE = ("Dry", "Damp")


def replace_mode(config: dict) -> str:
    v = config.get("replace_morning_post", "always")
    if v is True:
        return "always"
    if v is False:
        return "never"
    return str(v)


def changed_since_morning(morning: dict, forecasts: list[RouteForecast], config: dict, day,
                          share: float = 0.25) -> tuple[bool, str]:
    """Compare the 1pm forecast with this morning's ({(route_id, hour): status}).

    It counts as changed when the ride-home answer flips between rideable (dry/damp) and
    wet/rain, or when at least `share` of the route-hours left in the day flip that way.
    Small moves like dry -> damp don't count."""
    if not morning:
        return True, "no morning forecast to compare with"
    flips, total = 0, 0
    for fc in forecasts:
        for h in fc.hours:
            old = morning.get((fc.route["id"], h.hour))
            if old is None:
                continue
            total += 1
            flips += (old in RIDEABLE) != (h.status in RIDEABLE)
    first = forecasts[0].hours[0].hour
    for w in commute(config, forecasts, day):
        if w.start < first:
            continue
        # same rule as window(): each route's worst hour in the window, then the middle route
        worst = {}
        for r in w.route_status:
            hs = [morning[(r, hr)] for hr in range(w.start, w.end) if (r, hr) in morning]
            if hs:
                worst[r] = max(hs, key=STATUSES.index)
        if worst:
            ranked = sorted(worst.values(), key=STATUSES.index)
            before = ranked[len(ranked) // 2]
            if (before in RIDEABLE) != (w.status in RIDEABLE):
                return True, f"{w.label.lower()} was {before.lower()}, now {w.status.lower()}"
    if total and flips / total >= share:
        return True, f"{flips} of {total} route-hours flipped between rideable and wet"
    return False, f"only {flips} of {total} route-hours flipped"


# ---------------------------------------------------------------- do the routes differ today?

def _rideable_hours(fc: RouteForecast) -> int:
    return sum(1 for h in fc.hours if h.daylight and h.status in RIDEABLE)


def _dry_from(fc: RouteForecast):
    """First hour the route is dry, if it starts the day not dry (None otherwise)."""
    if fc.hours[0].status == "Dry":
        return None
    return next((h.hour for h in fc.hours if h.status == "Dry"), None)


def routes_agree(forecasts: list[RouteForecast]) -> bool:
    """True when every route tells the same story, so one slide can stand for all of them.

    Same thresholds as the backtest: routes disagree when, for 2+ hours, some are
    rideable (dry/damp) while others are wet/raining, or their statuses differ for
    3+ hours, or the first and last route to dry are 2+ hours apart."""
    n = len(forecasts[0].hours)
    split = sum(1 for k in range(n)
                if len({f.hours[k].status in RIDEABLE for f in forecasts}) > 1)
    differ = sum(1 for k in range(n) if len({f.hours[k].status for f in forecasts}) > 1)
    dried = [x for x in (_dry_from(f) for f in forecasts) if x is not None]
    spread = max(dried) - min(dried) if len(dried) >= 2 else 0
    return split < 2 and differ < 3 and spread < 2


def representative(forecasts: list[RouteForecast]) -> RouteForecast:
    """The route closest to the middle of the pack, hour by hour."""
    sev = {s: i for i, s in enumerate(STATUSES)}
    n = len(forecasts[0].hours)
    med = []
    for k in range(n):
        vals = sorted(sev[f.hours[k].status] for f in forecasts)
        med.append(vals[len(vals) // 2])
    return min(forecasts, key=lambda f: sum(abs(sev[h.status] - m) for h, m in zip(f.hours, med)))


def contrast_line(forecasts: list[RouteForecast]) -> str | None:
    """On days the routes differ, name the extremes, e.g.
    'False Creek Seawall dry by 1pm, Union-Adanac not until 4pm'."""
    if routes_agree(forecasts):
        return None
    short = lambda f: f.route.get("short", f.route["name"])  # noqa: E731
    dried = [(x, f) for f in forecasts if (x := _dry_from(f)) is not None]
    never = [f for f in forecasts if f.hours[0].status != "Dry" and _dry_from(f) is None]
    if len(dried) >= 2 and max(x for x, _ in dried) - min(x for x, _ in dried) >= 2:
        first = min(dried, key=lambda t: t[0])
        last = max(dried, key=lambda t: t[0])
        tail = f"{short(never[0])} stays wet" if never else f"{short(last[1])} not until {fmt_hour(last[0])}"
        return f"{short(first[1])} dry by {fmt_hour(first[0])}, {tail}"
    ranked = sorted(forecasts, key=_rideable_hours)
    if _rideable_hours(ranked[-1]) - _rideable_hours(ranked[0]) >= 2:
        return f"Driest: {short(ranked[-1])}. Wettest: {short(ranked[0])}"
    return None

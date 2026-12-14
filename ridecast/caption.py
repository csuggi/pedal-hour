"""Instagram caption for the daily post.

Instagram allows at most 5 hashtags. The first line shows before "more", so it
carries the verdict with some personality; it rotates by date so the account
doesn't repeat itself word for word. Route names stay in the text because
Instagram search matches caption keywords.
"""
from __future__ import annotations

from datetime import date

from .model import RouteForecast, commute, contrast_line, fmt_hour, headline, routes_agree

ICON = {"Dry": "\U0001F7E2", "Damp": "\U0001F7E1", "Wet": "\U0001F535", "Rain": "\U0001F327️"}

HASHTAGS = "#vancouvercycling #bikevancouver #vancouver #northshore #pedalhour"  # max 5

HOOKS = {
    "dry": [
        "Dry roads everywhere. No excuses today.",
        "Bone-dry pavement on every route we track. Go ride.",
        "Fenders can take the day off.",
        "Dry all day across Vancouver and the North Shore.",
    ],
    "drying": [
        "Roads drying by {t}. Plan the long lunch.",
        "Wet start, dry finish. Things open up around {t}.",
        "Give it until {t} and the roads come good.",
        "Patience pays: dry pavement from about {t}.",
    ],
    "dry_then_rain": [
        "Dry until {t}. Ride early.",
        "Get out before {t}. Rain likely moves in after.",
        "The morning is the window. Rain likely around {t}.",
        "Dry now, wet later. Front-load your ride.",
    ],
    "wet": [
        "Wet day. Fenders on.",
        "Full rain-gear kind of day.",
        "Roads stay wet all day. Slow commute, dry socks.",
        "Splash day. Budget extra time.",
    ],
    "mixed": [
        "Mixed bag on the roads today. Find your route.",
        "Route-by-route kind of day. Swipe to find yours.",
        "Some routes dry, some don't. Pick wisely.",
    ],
}

CALLS = [
    "Riding with someone today? Send them this.",
    "Save this for your ride home.",
    "Rode one of these? Tell us how wet it actually was.",
]


def _day_type(main: str) -> tuple[str, str | None]:
    """Map the cover headline to a hook family and the time it mentions."""
    t = None
    for word in main.replace(".", " ").replace(",", " ").split():
        if word.endswith(("am", "pm")) or word in ("noon", "midnight"):
            t = word
    if main.startswith("Dry roads"):
        return "dry", t
    if main.startswith("Roads drying"):
        return "drying", t
    if main.startswith("Dry until"):
        return "dry_then_rain", t
    if main.startswith("Wet"):
        return "wet", t
    return "mixed", t


def build(config, forecasts: list[RouteForecast], day: date, afternoon: bool = False) -> str:
    main, sub = headline(forecasts, afternoon=afternoon)
    kind, t = _day_type(main)
    n = day.toordinal()
    hooks = HOOKS[kind]
    hook = hooks[n % len(hooks)].format(t=t or "midday")
    if afternoon:  # the 1pm update replaces the morning post
        hook = f"Updated at {fmt_hour(forecasts[0].hours[0].hour)}: {main.rstrip('.')}."
        sub = sub.replace("Best window on most routes", "Best window this afternoon")

    lines = [hook, f"{sub}."]
    first = forecasts[0].hours[0].hour
    wins = [w for w in commute(config, forecasts, day) if w.start >= first]
    if wins:
        lines.append("  ·  ".join(
            f"{w.label} {w.hours_text}: {w.status.lower()}"
            f"{' (less certain, update after ' + fmt_hour(config.get('story_start_hour', 13)) + ')' if w.uncertain else ''}"
            for w in wins))

    # One standout detail: weather extremes first, else the earliest-drying route.
    gust = max(f.gust_max for f in forecasts)
    tmax = max(f.temp_range[1] for f in forecasts)
    if gust >= 45:
        windiest = max(forecasts, key=lambda f: f.gust_max)
        lines.append(f"Gusts to {gust:.0f} km/h around {windiest.route['name']}. Hold the bars on the bridges.")
    elif tmax >= 28:
        lines.append(f"Up to {tmax:.0f}°C this afternoon. Ride early and bring water.")
    else:
        drying = [f for f in forecasts if any(h.status == "Dry" for h in f.hours)]
        if drying and kind in ("drying", "mixed") and not contrast_line(forecasts):
            first = min(drying, key=lambda f: next(h.hour for h in f.hours if h.status == "Dry"))
            hr = next(h.hour for h in first.hours if h.status == "Dry")
            lines.append(f"{first.route['name']} dries first, around {fmt_hour(hr)}.")

    contrast = contrast_line(forecasts)
    if contrast:
        lines.append(f"{contrast}.")
    elif routes_agree(forecasts):
        lines.append("Same story on every route today.")

    lines.append("")
    for fc in forecasts:
        # icon = what most of the daylight hours look like
        day_hours = [h for h in fc.hours if h.daylight] or fc.hours
        counts = {}
        for h in day_hours:
            counts[h.status] = counts.get(h.status, 0) + 1
        icon = ICON[max(counts, key=counts.get)]
        lines.append(f"{icon} {fc.route['name']}: {fc.summary}")
    lines += [
        "",
        CALLS[n % len(CALLS)],
        "",
        "Model estimate from rain, sun, wind and shade, not a guarantee.",
        "",
        HASHTAGS,
    ]
    return "\n".join(lines)[:2200]

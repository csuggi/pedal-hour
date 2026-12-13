"""Instagram caption for the daily post (max 2,200 characters, 30 hashtags)."""
from __future__ import annotations

from datetime import date

from .model import RouteForecast, headline

ICON = {"Dry": "\U0001F7E2", "Damp": "\U0001F7E1", "Wet": "\U0001F535", "Rain": "\U0001F327️"}

HASHTAGS = (
    "#pedalhour #vancouver #vancouvercycling #bikevancouver #cyclingvancouver #yvr "
    "#roadcycling #bikecommute #northshore #vancouverweather #cycling"
)


def build(config, forecasts: list[RouteForecast], day: date) -> str:
    main, sub = headline(forecasts)
    lines = [
        f"{main}. {sub}.",
        f"{day.strftime('%A, %B')} {day.day}",
        "",
    ]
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
        "Swipe for hour-by-hour surface, wind and the best window on each route.",
        "Rode one today? Comment with how the road actually was. It helps tune the model.",
        "",
        "Estimate from rain, sun, wind and shade, not a guarantee. Weather data: Open-Meteo.com",
        "",
        HASHTAGS,
    ]
    text = "\n".join(lines)
    return text[:2200]

"""Render the carousel: cover, one slide per route, and a closing 'how it works' slide.

All slides are 1080x1350 (Instagram 4:5 portrait) JPEGs.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .model import (RouteForecast, commute, commute_headline, contrast_line, fmt_hour, headline,
                    representative, routes_agree, score_label)

W, H = 1080, 1350
M = 72  # outer margin

BG = (244, 241, 234)
INK = (20, 24, 31)
MUTED = (96, 104, 115)
LINE = (220, 214, 202)
CARD = (255, 253, 248)
STATUS_COLORS = {
    "Dry": (47, 158, 107),
    "Damp": (227, 162, 26),
    "Wet": (60, 116, 214),
    "Rain": (31, 58, 147),
}
NIGHT_TINT = (0, 0, 0, 70)

# Inter comes from the fonts-inter system package (the workflow installs it);
# a local fonts/ folder is used first if you add one.
FONT_DIRS = [Path(__file__).resolve().parents[1] / "fonts", Path("/usr/share/fonts/opentype/inter")]


def font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    files = {
        "regular": "Inter-Regular.otf",
        "medium": "Inter-Medium.otf",
        "semibold": "Inter-SemiBold.otf",
        "bold": "Inter-Bold.otf",
        "display": "InterDisplay-Bold.otf",
    }
    for d in FONT_DIRS:
        path = d / files[weight]
        if path.exists():
            return ImageFont.truetype(str(path), size)
    raise FileNotFoundError("Inter font not found: install it with 'sudo apt-get install fonts-inter' "
                            "or put the Inter .otf files in a fonts/ folder")


LOGO_PATH = Path(__file__).resolve().parents[1] / "assets" / "logo.png"
_logo_cache: dict = {}


def logo(size: int) -> Image.Image | None:
    """The round Pedal Hour logo at `size` px (None if the asset is missing)."""
    if size not in _logo_cache:
        _logo_cache[size] = (Image.open(LOGO_PATH).convert("RGBA").resize((size, size), Image.LANCZOS)
                             if LOGO_PATH.exists() else None)
    return _logo_cache[size]


def paste_logo(im: Image.Image, x: int, y: int, size: int) -> None:
    lg = logo(size)
    if lg:
        im.paste(lg, (int(x), int(y)), lg)


def brand_line(d, x, y, text: str, f, fill=INK) -> None:
    """Logo, then the brand line, vertically centred on the text."""
    size = int(f.size * 1.6)
    lg = logo(size)
    if lg:
        paste_logo(d._image, x, y + f.size * 0.62 - size / 2, size)
        x += size + int(f.size * 0.45)
    d.text((x, y), text, font=f, fill=fill)


def text_w(d: ImageDraw.ImageDraw, s: str, f) -> int:
    return int(d.textlength(s, font=f))


def wrap(d, s: str, f, max_w: int) -> list[str]:
    lines, cur = [], ""
    for word in s.split():
        trial = f"{cur} {word}".strip()
        if text_w(d, trial, f) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def draw_lines(d, xy, lines, f, fill, spacing=1.12):
    x, y = xy
    for ln in lines:
        d.text((x, y), ln, font=f, fill=fill)
        y += int(f.size * spacing)
    return y


def new_slide():
    im = Image.new("RGB", (W, H), BG)
    return im, ImageDraw.Draw(im, "RGBA")


def header(d, config, day: date, right: str | None = None, tag: str | None = None):
    f = font("semibold", 28)
    brand_line(d, M, M, config["brand"].upper() + (f"  ·  {tag}" if tag else ""), f)
    ds = day.strftime("%A, %B ") + str(day.day)
    fr = font("medium", 28)
    d.text((W - M - text_w(d, right or ds, fr), M), right or ds, font=fr, fill=MUTED)
    d.line([(M, M + 50), (W - M, M + 50)], fill=LINE, width=2)


def footer(d, config, left: str, page: int, pages: int):
    f = font("medium", 26)
    y = H - M - 14
    d.line([(M, y - 26), (W - M, y - 26)], fill=LINE, width=2)
    d.text((M, y - 8), left, font=f, fill=MUTED)
    pg = f"{config.get('handle', '')}   {page}/{pages}"
    d.text((W - M - text_w(d, pg, f), y - 8), pg, font=f, fill=MUTED)


def legend(d, x, y, uncertain=False):
    f = font("medium", 28)
    for name, col in STATUS_COLORS.items():
        d.rounded_rectangle([x, y + 5, x + 26, y + 31], radius=6, fill=col)
        d.text((x + 32, y), name, font=f, fill=INK)
        x += 32 + text_w(d, name, f) + 34
    if uncertain:
        d.rounded_rectangle([x, y + 5, x + 26, y + 31], radius=6, fill=MUTED)
        hatch(d, (x, y + 5, x + 26, y + 31), 6, spacing=8, width=3)
        d.text((x + 32, y), "Less certain", font=f, fill=INK)
        x += 32 + text_w(d, "Less certain", f) + 34
    return x


def hatch(d, box, radius, spacing=13, width=4, fill=(255, 255, 255, 95)):
    """Diagonal stripes over a box: marks hours that are further ahead and less certain."""
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    w, h = x1 - x0, y1 - y0
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    for off in range(-h, w + h, spacing):
        ld.line([(off, h), (off + h, 0)], fill=fill, width=width)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    d._image.paste(layer, (x0, y0), Image.composite(layer, Image.new("RGBA", (w, h)), mask))


def strip(d, fc: RouteForecast, x, y, w, h, radius=8, show_scores=False):
    n = len(fc.hours)
    gap = 3
    cw = (w - gap * (n - 1)) / n
    for k, hr in enumerate(fc.hours):
        x0 = x + k * (cw + gap)
        d.rounded_rectangle([x0, y, x0 + cw, y + h], radius=radius, fill=STATUS_COLORS[hr.status])
        if hr.uncertain:
            hatch(d, (x0, y, x0 + cw, y + h), radius)
        if show_scores:
            f = font("semibold", 32 if cw >= 64 else 28)
            s = str(hr.score)
            d.text((x0 + cw / 2 - text_w(d, s, f) / 2, y + h / 2 - f.size * 0.6), s, font=f, fill=(255, 255, 255))
    return cw, gap


def hour_ticks(d, fc: RouteForecast, x, y, w, size=26):
    n = len(fc.hours)
    gap = 3
    cw = (w - gap * (n - 1)) / n
    f = font("medium", size)
    for k, hr in enumerate(fc.hours):
        if (hr.hour - fc.hours[0].hour) % 2 == 0:
            lab = fmt_hour(hr.hour)
            cx = x + k * (cw + gap) + cw / 2
            tx = min(max(cx - text_w(d, lab, f) / 2, x), x + w - text_w(d, lab, f))
            d.text((tx, y), lab, font=f, fill=MUTED)


def window_text(fc: RouteForecast) -> str:
    if not fc.best_window:
        return "No good window"
    a, b = fc.best_window
    if b - a >= 10:
        return "All day"
    return f"{fmt_hour(a)} to {fmt_hour(b)}"


# ---------------------------------------------------------------- cover

def update_tag(config) -> str:
    return "UPDATED " + fmt_hour(config.get("story_start_hour", 13)).upper()


def cover(config, forecasts: list[RouteForecast], day: date, pages: int, afternoon: bool = False) -> Image.Image:
    im, d = new_slide()
    header(d, config, day, tag=update_tag(config) if afternoon else None)
    main, sub = headline(forecasts, afternoon=afternoon)
    if afternoon:
        sub = sub.replace(" on most routes", "")
    elif day.weekday() < 5:  # commuters first: answer "ride in? ride home?"
        main = commute_headline(commute(config, forecasts, day))
    contrast = contrast_line(forecasts)
    if contrast:  # routes differ today: name the extremes instead of the average window
        sub = contrast
    agree = routes_agree(forecasts)

    y = M + 84
    # Day badge: Instagram's feed isn't in time order, so say plainly which day this is,
    # big enough to read on the profile grid.
    f_badge = font("bold", 36)
    badge = f"{day.strftime('%a').upper()} {day.strftime('%b').upper()} {day.day}"
    bw = text_w(d, badge, f_badge) + 44
    d.rounded_rectangle([M, y, M + bw, y + 60], radius=30, fill=INK)
    d.text((M + 22, y + 10), badge, font=f_badge, fill=BG)
    y += 82
    size = 88  # shrink a long headline onto one line (down to 66px) so the route rows keep their room
    while size > 66 and text_w(d, main, font("display", size)) > W - 2 * M:
        size -= 2
    f_head = font("display", size)
    y = draw_lines(d, (M, y), wrap(d, main, f_head, W - 2 * M), f_head, INK, 1.04)
    y += 10
    f_sub = font("medium", 32)
    y = draw_lines(d, (M, y), wrap(d, sub, f_sub, W - 2 * M), f_sub, MUTED, 1.25)

    y += 28
    card_top = y
    rows = len(forecasts)
    row_h = min(100, int((H - M - 140 - card_top - 96) / rows))
    card_h = 28 + rows * row_h + 52
    d.rounded_rectangle([M - 24, card_top, W - M + 24, card_top + card_h], radius=28, fill=CARD)
    y = card_top + 30
    f_name = font("semibold", 32)
    f_win = font("medium", 28)
    for fc in forecasts:
        d.text((M, y), fc.route["name"], font=f_name, fill=INK)
        wt = "Best " + window_text(fc) if fc.best_window else "No good window"
        d.text((W - M - text_w(d, wt, f_win), y + 4), wt, font=f_win, fill=MUTED)
        strip(d, fc, M, y + 44, W - 2 * M, 28, radius=6)
        y += row_h
    hour_ticks(d, forecasts[0], M, y - 12, W - 2 * M)

    legend(d, M, card_top + card_h + 24, uncertain=any(h.uncertain for h in forecasts[0].hours))
    footer(d, config, "Same on every route today  →" if agree else "Swipe for each route  →", 1, pages)
    return im


# ---------------------------------------------------------------- route slide

def route_slide(config, fc: RouteForecast, day: date, page: int, pages: int, afternoon: bool = False) -> Image.Image:
    im, d = new_slide()
    header(d, config, day, tag=update_tag(config) if afternoon else None)
    r = fc.route

    y = M + 84
    f_name = font("display", 76)
    y = draw_lines(d, (M, y), wrap(d, r["name"], f_name, W - 2 * M), f_name, INK, 1.05)
    f_meta = font("medium", 30)
    meta = r.get("meta") or f"{r.get('area', '')}  ·  {r.get('kind', '')}  ·  {r.get('distance_km', '?')} km"
    if text_w(d, meta, f_meta) > W - 2 * M:  # too long: drop the route type
        meta = f"{r.get('area', '')}  ·  {r.get('distance_km', '?')} km"
    d.text((M, y + 6), meta, font=f_meta, fill=MUTED)
    y += 70

    f_sum = font("semibold", 44)
    y = draw_lines(d, (M, y), wrap(d, fc.summary, f_sum, W - 2 * M), f_sum, INK, 1.2)
    y += 30

    # chart card
    card_top = y
    card_h = 290
    d.rounded_rectangle([M - 24, card_top, W - M + 24, card_top + card_h], radius=28, fill=CARD)
    f_lab = font("semibold", 26)
    d.text((M, card_top + 24), "SURFACE + RIDE SCORE", font=f_lab, fill=MUTED)
    n_h = len(fc.hours)
    cw_h = (W - 2 * M - 3 * (n_h - 1)) / n_h
    first_u = next((k for k, h in enumerate(fc.hours) if h.uncertain), None)
    if first_u is not None:
        ux = M + first_u * (cw_h + 3)
        rl = "LESS CERTAIN"
        d.text((W - M - text_w(d, rl, f_lab), card_top + 24), rl, font=f_lab, fill=MUTED)
        d.line([(ux, card_top + 58), (W - M, card_top + 58)], fill=MUTED, width=3)
        d.line([(ux, card_top + 50), (ux, card_top + 58)], fill=MUTED, width=3)
    sy = card_top + 68
    strip(d, fc, M, sy, W - 2 * M, 84, radius=10, show_scores=True)

    # rain bars under the strip
    by = sy + 92
    bar_h = 46
    n = len(fc.hours)
    gap = 3
    cw = (W - 2 * M - gap * (n - 1)) / n
    for k, hr in enumerate(fc.hours):
        x0 = M + k * (cw + gap)
        prob_h = bar_h * hr.rain_prob / 100
        d.rectangle([x0, by + bar_h - prob_h, x0 + cw, by + bar_h], fill=(60, 116, 214, 60))
        mm_h = min(bar_h, bar_h * hr.rain_mm / 2.0)
        if mm_h > 0:
            d.rectangle([x0 + cw * 0.25, by + bar_h - mm_h, x0 + cw * 0.75, by + bar_h], fill=STATUS_COLORS["Rain"])
    hour_ticks(d, fc, M, by + bar_h + 8, W - 2 * M)

    # stats grid
    y = card_top + card_h + 28
    tmin, tmax = fc.temp_range
    stats = [
        ("BEST WINDOW", window_text(fc), f"Score {max(h.score for h in fc.hours)}, {score_label(max(h.score for h in fc.hours)).lower()}"),
        ("TEMPERATURE", f"{tmin:.0f}° to {tmax:.0f}°C", "In daylight"),
        ("WIND", f"{fc.wind_dir} {fc.wind_max:.0f} km/h", f"Gusts to {fc.gust_max:.0f} km/h"),
        (("RAIN FROM " + fmt_hour(fc.hours[0].hour).upper() if afternoon else "RAIN TODAY")
         if fc.rain_total >= 0.1 else "UV INDEX",
         f"{fc.rain_total:.1f} mm" if fc.rain_total >= 0.1 else f"{fc.uv_max:.0f} max",
         f"UV max {fc.uv_max:.0f}" if fc.rain_total >= 0.1 else ("Sunscreen" if fc.uv_max >= 6 else "Low to moderate")),
    ]
    cell_w = (W - 2 * M - 24) / 2
    cell_h = 158
    f_k = font("semibold", 26)
    f_v = font("bold", 44)
    f_s = font("medium", 28)
    for k, (key, val, small) in enumerate(stats):
        cx = M + (k % 2) * (cell_w + 24)
        cy = y + (k // 2) * (cell_h + 20)
        d.rounded_rectangle([cx - 4, cy, cx + cell_w + 4, cy + cell_h], radius=22, fill=CARD)
        d.text((cx + 22, cy + 18), key, font=f_k, fill=MUTED)
        d.text((cx + 22, cy + 52), val, font=f_v, fill=INK)
        d.text((cx + 22, cy + 110), small, font=f_s, fill=MUTED)
    y += 2 * cell_h + 20 + 22

    if fc.lagging_point:
        lag_from = fc.point_dry_from.get(fc.lagging_point)
        when = f"not dry until {fmt_hour(lag_from)}" if lag_from is not None else "stays wet all day"
        msg = f"Slowest to dry: {fc.lagging_point}, {when}."
        f_n = font("medium", 30)
        lines = wrap(d, msg, f_n, W - 2 * M)
        box_h = 36 + len(lines) * 38
        d.rounded_rectangle([M - 24, y, W - M + 24, y + box_h], radius=20, fill=(227, 162, 26, 40))
        draw_lines(d, (M, y + 16), lines, f_n, INK, 1.25)

    footer(d, config, "Estimate. Watch for puddles and leaves.", page, pages)
    return im


# ---------------------------------------------------------------- closing slide

def how_it_works(config, day: date, page: int, pages: int) -> Image.Image:
    im, d = new_slide()
    header(d, config, day)
    y = M + 92
    f_h = font("display", 84)
    y = draw_lines(d, (M, y), ["How this works"], f_h, INK)
    y += 24
    f_b = font("regular", 32)
    paras = [
        "Every morning we take the last two days of rain plus today's forecast and estimate how much water is still on each route, hour by hour.",
        "Sun, wind and dry air dry the surface. Shade from trees and cliffs slows it down, and car traffic speeds it up.",
        "The ride score (0 to 100) adds rain chance, wind, cold, heat and UV.",
    ]
    for ptxt in paras:
        y = draw_lines(d, (M, y), wrap(d, ptxt, f_b, W - 2 * M), f_b, INK, 1.38)
        y += 22

    y += 16
    d.rounded_rectangle([M - 24, y, W - M + 24, y + 250], radius=28, fill=INK)
    f_c = font("display", 50)
    f_c2 = font("medium", 30)
    d.text((M, y + 40), "Did we get it right?", font=f_c, fill=BG)
    yy = draw_lines(d, (M, y + 112), wrap(d, "Comment with your route and what the road was like. Every report makes tomorrow's forecast better.", f_c2, W - 2 * M), f_c2, (210, 214, 220), 1.3)

    f_s = font("medium", 26)
    draw_lines(d, (M, H - M - 136), wrap(d, "It's an estimate, not a guarantee. Weather data by Open-Meteo.com (CC BY 4.0).", f_s, W - 2 * M), f_s, MUTED, 1.3)
    footer(d, config, "Save this post to check routes later", page, pages)
    return im


def all_routes(forecasts: list[RouteForecast]) -> RouteForecast:
    """A stand-in 'route' for days when every route is the same: the middle route's
    hours, the day's extremes for wind, and the slowest-drying spot anywhere."""
    rep = representative(forecasts)
    lag_label, lag_from = None, {}
    lagging = [(f, f.point_dry_from.get(f.lagging_point)) for f in forecasts if f.lagging_point]
    if lagging:
        f, hr = max(lagging, key=lambda t: 99 if t[1] is None else t[1])
        lag_label = f"{f.lagging_point} ({f.route.get('short', f.route['name'])})"
        lag_from = {lag_label: hr}
    route = {"id": "all", "name": f"All {len(forecasts)} routes",
             "meta": "Same story on every route we track today"}
    return RouteForecast(route, rep.hours, rep.best_window, rep.summary, lag_label, lag_from)


def render_all(config, forecasts: list[RouteForecast], day: date, out_dir: Path,
               afternoon: bool = False) -> list[Path]:
    """afternoon=True: the 1pm update carousel (fresh forecast from 1pm, replaces the morning post)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if routes_agree(forecasts):
        # Every route tells the same story (most dry summer days, steady rain): one
        # slide stands for all of them, instead of 8 near-identical slides.
        pages = 3
        images = [cover(config, forecasts, day, pages, afternoon),
                  route_slide(config, all_routes(forecasts), day, 2, pages, afternoon),
                  how_it_works(config, day, pages, pages)]
    else:
        pages = len(forecasts) + 2
        if pages > 10:
            raise ValueError("Instagram carousels allow at most 10 slides; use 8 routes or fewer.")
        images = [cover(config, forecasts, day, pages, afternoon)]
        for i, fc in enumerate(forecasts):
            images.append(route_slide(config, fc, day, i + 2, pages, afternoon))
        images.append(how_it_works(config, day, pages, pages))
    paths = []
    for i, im in enumerate(images, 1):
        p = out_dir / f"slide_{i:02d}.jpg"
        im.save(p, "JPEG", quality=90, subsampling=0)
        paths.append(p)
    return paths


# ---------------------------------------------------------------- 1pm Story

SW, SH = 1080, 1920       # Instagram Story size
SAFE_TOP, SAFE_BOTTOM = 250, 1670  # keep content clear of the Story header and reply bar


def story(config, forecasts: list[RouteForecast], day: date) -> Image.Image:
    im = Image.new("RGB", (SW, SH), BG)
    d = ImageDraw.Draw(im, "RGBA")
    main, sub = headline(forecasts, afternoon=True)
    start = forecasts[0].hours[0].hour

    y = SAFE_TOP
    f_tag = font("semibold", 30)
    tag = f"{config['brand'].upper()}  ·  {'RIDE HOME UPDATE' if day.weekday() < 5 else 'AFTERNOON UPDATE'}"
    brand_line(d, M, y, tag, f_tag)
    f_time = font("medium", 30)
    d.text((M, y + 44), f"{day.strftime('%A')}, fresh forecast at {fmt_hour(start)}", font=f_time, fill=MUTED)
    y += 120

    f_head = font("display", 96)
    y = draw_lines(d, (M, y), wrap(d, main, f_head, SW - 2 * M), f_head, INK, 1.04)
    y += 14
    f_sub = font("medium", 36)
    sub = sub.replace("Best window on most routes", "Ride home window").replace(" on most routes", "")
    y = draw_lines(d, (M, y), wrap(d, sub, f_sub, SW - 2 * M), f_sub, MUTED, 1.25)
    y += 40

    card_top = y
    rows = len(forecasts)
    card_bottom_max = SAFE_BOTTOM - 150  # room for the legend and footer below the card
    row_h = min(118, int((card_bottom_max - card_top - 34 - 56) / rows))
    card_h = 34 + rows * row_h + 56
    d.rounded_rectangle([M - 24, card_top, SW - M + 24, card_top + card_h], radius=32, fill=CARD)
    y = card_top + 34
    f_name = font("semibold", 36)
    f_win = font("medium", 30)
    for fc in forecasts:
        d.text((M, y), fc.route["name"], font=f_name, fill=INK)
        wt = window_text(fc) if fc.best_window else "No good window"
        d.text((SW - M - text_w(d, wt, f_win), y + 4), wt, font=f_win, fill=MUTED)
        strip(d, fc, M, y + 50, SW - 2 * M, 40, radius=8)
        y += row_h
    hour_ticks(d, forecasts[0], M, y - 4, SW - 2 * M, size=30)

    legend(d, M, card_top + card_h + 34)
    f_foot = font("medium", 30)
    d.text((M, SAFE_BOTTOM - 40), "Morning post has the full route details", font=f_foot, fill=MUTED)
    h = config.get("handle", "")
    d.text((SW - M - text_w(d, h, f_foot), SAFE_BOTTOM - 40), h, font=f_foot, fill=MUTED)
    return im


def render_story(config, forecasts: list[RouteForecast], day: date, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / "story.jpg"
    story(config, forecasts, day).save(p, "JPEG", quality=90, subsampling=0)
    return p


# ---------------------------------------------------------------- 6:37am commute Story

def commute_story(config, forecasts: list[RouteForecast], day: date) -> Image.Image:
    """One glance for people checking Instagram in bed: ride in, ride home, per route."""
    im = Image.new("RGB", (SW, SH), BG)
    d = ImageDraw.Draw(im, "RGBA")
    wins = commute(config, forecasts, day)
    weekend = day.weekday() >= 5

    y = SAFE_TOP
    f_tag = font("semibold", 30)
    tag = f"{config['brand'].upper()}  ·  {'WEEKEND RIDE' if weekend else 'YOUR COMMUTE'}"
    brand_line(d, M, y, tag, f_tag)
    f_time = font("medium", 30)
    d.text((M, y + 44), day.strftime("%A, %B ") + str(day.day), font=f_time, fill=MUTED)
    y += 116

    f_head = font("display", 84)
    y = draw_lines(d, (M, y), wrap(d, commute_headline(wins), f_head, SW - 2 * M), f_head, INK, 1.04)
    y += 30

    # two big window cards
    gap = 24
    cw = (SW - 2 * M + 48 - gap) / 2
    ch = 380
    f_lab = font("semibold", 30)
    f_hrs = font("medium", 30)
    f_big = font("display", 72)
    f_adv = font("medium", 30)
    f_meta = font("medium", 28)
    for k, w in enumerate(wins):
        x0 = M - 24 + k * (cw + gap)
        d.rounded_rectangle([x0, y, x0 + cw, y + ch], radius=32, fill=CARD)
        d.text((x0 + 28, y + 26), w.label.upper(), font=f_lab, fill=INK)
        d.text((x0 + 28, y + 66), w.hours_text, font=f_hrs, fill=MUTED)
        bx0, by0, bx1, by1 = x0 + 24, y + 112, x0 + cw - 24, y + 212
        d.rounded_rectangle([bx0, by0, bx1, by1], radius=20, fill=STATUS_COLORS[w.status])
        if w.uncertain:
            hatch(d, (bx0, by0, bx1, by1), 20)
        word = {"Rain": "Rain"}.get(w.status, w.status)
        d.text((bx0 + 24, by0 + 8), word, font=f_big, fill=(255, 255, 255))
        draw_lines(d, (x0 + 28, by1 + 16), wrap(d, w.advice, f_adv, cw - 56), f_adv, INK, 1.22)
        meta = f"{w.temp:.0f}°C  ·  wind {w.wind:.0f} km/h"
        d.text((x0 + 28, y + ch - 48), meta, font=f_meta, fill=MUTED)
    y += ch + 20
    later = [w for w in wins if w.uncertain]
    if later:  # point people at the 1pm update instead of overselling a 6am guess
        upd = fmt_hour(config.get("story_start_hour", 13))
        note = f"{later[0].label} is less certain this early. Check back after {upd} for the update."
        f_note = font("semibold", 30)
        lines = wrap(d, note, f_note, SW - 2 * M - 20)
        nh = 28 + len(lines) * 38
        d.rounded_rectangle([M - 24, y, SW - M + 24, y + nh], radius=24, fill=(227, 162, 26, 45))
        draw_lines(d, (M, y + 14), lines, f_note, INK, 1.27)
        y += nh + 20
    else:
        y += 8

    # per-route grid
    rows = len(forecasts)
    card_bottom = SAFE_BOTTOM - 64
    head_h = 70
    row_h = min(62, int((card_bottom - y - head_h - 20) / rows))
    card_h = head_h + rows * row_h + 20
    d.rounded_rectangle([M - 24, y, SW - M + 24, y + card_h], radius=32, fill=CARD)
    chip_w, chip_h = 150, row_h - 18
    cx = [SW - M - 2 * chip_w - 16, SW - M - chip_w]
    f_col = font("semibold", 26)
    d.text((M, y + 26), "BY ROUTE", font=f_col, fill=MUTED)
    short = ["IN", "HOME"] if not weekend else ["AM", "PM"]
    for k in range(2):
        d.text((cx[k] + chip_w / 2 - text_w(d, short[k], f_col) / 2, y + 26), short[k], font=f_col, fill=MUTED)
    ry = y + head_h
    f_name = font("semibold", 32)
    f_chip = font("semibold", min(26, chip_h - 12))
    for fc in forecasts:
        name = fc.route["name"]
        while text_w(d, name, f_name) > cx[0] - M - 20:
            name = name[:-2].rstrip() + "…"
        d.text((M, ry + (row_h - 40) / 2), name, font=f_name, fill=INK)
        for k, w in enumerate(wins):
            st = w.route_status[fc.route["id"]]
            box = (cx[k], ry + 6, cx[k] + chip_w, ry + 6 + chip_h)
            d.rounded_rectangle(box, radius=10, fill=STATUS_COLORS[st])
            if w.uncertain:
                hatch(d, box, 10, spacing=10, width=3)
            d.text((cx[k] + chip_w / 2 - text_w(d, st, f_chip) / 2, ry + 6 + chip_h / 2 - f_chip.size * 0.62), st,
                   font=f_chip, fill=(255, 255, 255))
        ry += row_h

    f_foot = font("medium", 30)
    d.text((M, SAFE_BOTTOM - 40), "Hour by hour in today's post", font=f_foot, fill=MUTED)
    h = config.get("handle", "")
    d.text((SW - M - text_w(d, h, f_foot), SAFE_BOTTOM - 40), h, font=f_foot, fill=MUTED)
    return im


def render_commute_story(config, forecasts: list[RouteForecast], day: date, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / "story.jpg"
    commute_story(config, forecasts, day).save(p, "JPEG", quality=90, subsampling=0)
    return p

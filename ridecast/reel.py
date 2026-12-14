"""Weekly Reel: the week's commutes at a glance, posted Sunday evening.

Reels are what Instagram shows to people who don't follow the account yet, so
this is the account's main way of finding new riders. It is a ~13 second,
1080x1920 video:

  1. title card        "Your week on the bike"
  2. the week          one row per day, revealed one by one: morning and evening windows
  3. follow card       "Daily commute check at 6:37am"

Days two or more ahead are hatched: a forecast that far out is a rough guide.
Rendered with Pillow, encoded with ffmpeg (H.264 + silent AAC track).
"""
from __future__ import annotations

import subprocess
from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageDraw

from . import model
from .slides import (BG, CARD, INK, M, MUTED, STATUS_COLORS, brand_line, draw_lines, font, hatch, paste_logo,
                     text_w, wrap)

RW, RH = 1080, 1920
FPS = 30
SAFE_TOP, SAFE_BOTTOM = 260, 1560   # Reels cover the bottom with caption and buttons
T_TITLE, T_ROW, T_HOLD, T_END = 2.2, 0.55, 3.2, 2.6
SEV = {s: i for i, s in enumerate(model.STATUSES)}


def week(config: dict, wx: dict, day: date) -> list[tuple[date, list[model.Window]]]:
    """The 7 days after `day`, each with its two windows."""
    out = []
    for k in range(1, 8):
        d = day + timedelta(days=k)
        fcs = model.forecast_all(config, wx, day=d.isoformat(), uncertain_from=99)
        if not fcs[0].hours:
            break  # weather data doesn't reach this far
        out.append((d, model.commute(config, fcs, d)))
    return out


def best_days(days) -> list[date]:
    weekdays = [(d, w) for d, w in days if d.weekday() < 5] or days
    score = {d: sum(SEV[x.status] for x in w) for d, w in weekdays}
    lo = min(score.values())
    return [d for d in score if score[d] == lo]


def headline(days) -> str:
    good = sum(1 for d, w in days if d.weekday() < 5 and all(x.status in ("Dry", "Damp") for x in w))
    wet = sum(1 for d, w in days if d.weekday() < 5 and all(x.status in ("Wet", "Rain") for x in w))
    best = best_days(days)
    if good >= 4:
        return "A dry week for bike commuting"
    if wet >= 4:
        return "A wet week. Fenders on."
    if len(best) == 1:
        return f"Best day to ride in: {best[0].strftime('%A')}"
    if len(best) <= 3:
        names = [d.strftime("%a") for d in best]
        return "Best days to ride in: " + (", ".join(names[:-1]) + " & " + names[-1])
    return "A mixed week on the bike"


# ---------------------------------------------------------------- layers

def _title(config, days) -> Image.Image:
    im = Image.new("RGB", (RW, RH), BG)
    d = ImageDraw.Draw(im, "RGBA")
    brand_line(d, M, SAFE_TOP, config["brand"].upper() + "  ·  WEEK AHEAD", font("semibold", 34))
    paste_logo(im, M, SAFE_TOP + 330, 190)
    a, b = days[0][0], days[-1][0]
    rng = f"{a.strftime('%b')} {a.day} to {b.strftime('%b') + ' ' if b.month != a.month else ''}{b.day}"
    f = font("display", 124)
    y = draw_lines(d, (M, SAFE_TOP + 570), ["Your week", "on the bike"], f, INK, 1.02)
    d.text((M, y + 30), rng + "  ·  Vancouver & North Shore", font=font("medium", 40), fill=MUTED)
    return im


def _grid_base(config, days) -> tuple[Image.Image, list[int], int]:
    im = Image.new("RGB", (RW, RH), BG)
    d = ImageDraw.Draw(im, "RGBA")
    brand_line(d, M, SAFE_TOP - 40, config["brand"].upper() + "  ·  WEEK AHEAD", font("semibold", 34))
    f_h = font("display", 84)
    y = draw_lines(d, (M, SAFE_TOP + 20), wrap(d, headline(days), f_h, RW - 2 * M), f_h, INK, 1.04)
    y += 30
    f_col = font("semibold", 30)
    cols = _cols()
    for k, lab in enumerate(["AM", "PM"]):
        d.text((cols[k] + 120 - text_w(d, lab, f_col) / 2, y), lab, font=f_col, fill=MUTED)
    y += 50
    row_h = min(130, int((SAFE_BOTTOM - 70 - y) / len(days)))
    tops = [y + i * row_h for i in range(len(days))]
    # legend
    f_l = font("medium", 30)
    x, ly = M, SAFE_BOTTOM - 40
    for name, col in STATUS_COLORS.items():
        d.rounded_rectangle([x, ly + 5, x + 28, ly + 33], radius=6, fill=col)
        d.text((x + 36, ly), name, font=f_l, fill=INK)
        x += 36 + text_w(d, name, f_l) + 30
    d.rounded_rectangle([x, ly + 5, x + 28, ly + 33], radius=6, fill=MUTED)
    hatch(d, (x, ly + 5, x + 28, ly + 33), 6, spacing=8, width=3)
    d.text((x + 36, ly), "Rough guide", font=f_l, fill=INK)
    return im, tops, row_h


def _cols() -> list[int]:
    return [RW - M - 2 * 240 - 16, RW - M - 240]


def _row(d_: date, wins, k: int, row_h: int) -> Image.Image:
    """One day's row as an RGBA layer (so it can slide and fade in)."""
    im = Image.new("RGBA", (RW, row_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im, "RGBA")
    d.rounded_rectangle([M - 24, 6, RW - M + 24, row_h - 6], radius=24, fill=CARD + (255,))
    d.text((M, row_h / 2 - 44), d_.strftime("%A"), font=font("bold", 44), fill=INK)
    sub = f"{d_.strftime('%b')} {d_.day}" + ("  ·  weekend" if d_.weekday() >= 5 else "")
    d.text((M, row_h / 2 + 6), sub, font=font("medium", 30), fill=MUTED)
    f_c = font("semibold", 34)
    for c, w in zip(_cols(), wins):
        box = (c, 20, c + 240, row_h - 20)
        d.rounded_rectangle(box, radius=16, fill=STATUS_COLORS[w.status] + (255,))
        if k >= 2:  # two or more days ahead: rough guide
            hatch(d, box, 16)
        d.text((c + 120 - text_w(d, w.status, f_c) / 2, row_h / 2 - 22), w.status, font=f_c, fill=(255, 255, 255))
    return im


def _end(config) -> Image.Image:
    im = Image.new("RGB", (RW, RH), INK)
    d = ImageDraw.Draw(im, "RGBA")
    paste_logo(im, M, SAFE_TOP + 300, 190)
    f = font("display", 104)
    y = draw_lines(d, (M, SAFE_TOP + 540), ["Ride in", "or not?"], f, BG, 1.02)
    f2 = font("medium", 44)
    y = draw_lines(d, (M, y + 40), wrap(d, "Every weekday at 6:37am: your ride in and ride home, route by route.",
                                         f2, RW - 2 * M), f2, (210, 214, 220), 1.3)
    d.text((M, y + 60), "Follow " + config.get("handle", ""), font=font("display", 64), fill=(227, 162, 26))
    return im


# ---------------------------------------------------------------- video

def _ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def frames(config, days):
    title, end = _title(config, days), _end(config)
    base, tops, row_h = _grid_base(config, days)
    rows = [_row(d_, w, k, row_h) for k, (d_, w) in enumerate(days)]
    n_title, n_row, n_hold, n_end = (int(x * FPS) for x in (T_TITLE, T_ROW, T_HOLD, T_END))
    fade = int(0.35 * FPS)

    for i in range(n_title):
        yield title
    grid_frames = n_row * len(days) + n_hold
    for i in range(grid_frames):
        fr = base.copy()
        t = i / FPS
        for k, layer in enumerate(rows):
            p = _ease((t - k * T_ROW) / 0.45)
            if p <= 0:
                continue
            a = layer
            if p < 1:  # fade in: scale the layer's own alpha
                a = layer.copy()
                a.putalpha(layer.getchannel("A").point(lambda v, p=p: int(v * p)))
            fr.paste(a, (int(60 * (1 - p)), tops[k]), a)
        if i < fade:  # cross-fade from the title card
            fr = Image.blend(title, fr, i / fade)
        yield fr
    last = fr
    for i in range(n_end):
        yield Image.blend(last, end, i / fade) if i < fade else end


def render(config, wx: dict, day: date, out_dir: Path) -> Path:
    days = week(config, wx, day)
    if len(days) < 5:
        raise RuntimeError(f"Only {len(days)} days of weather; the Reel needs forecast_days=8.")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "reel.mp4"
    # Original soundtrack generated in code (ridecast/sound.py): no licence to track.
    from . import sound
    length = (T_TITLE + T_ROW * len(days) + T_HOLD + T_END)
    music = out_dir / "music.wav"
    sound.write_wav(music, sound.render(config.get("reel_sound", "bell"), length))
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{RW}x{RH}", "-r", str(FPS), "-i", "-",
           "-i", str(music), "-map", "0:v", "-map", "1:a", "-af", "loudnorm=I=-16:TP=-1.5",
           "-shortest", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
           "-profile:v", "high", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
           "-movflags", "+faststart", str(path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fr in frames(config, days):
        proc.stdin.write(fr.convert("RGB").tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed")
    music.unlink()
    (out_dir / "caption.txt").write_text(caption(config, days))
    return path  # Instagram uses the first frame (the title card) as the cover


def caption(config, days) -> str:
    lines = [headline(days) + ".", ""]
    from .caption import ICON
    for d_, (a, b) in days:
        worst = max((a.status, b.status), key=lambda s: SEV[s])
        if d_.weekday() < 5:
            parts = f"{a.status.lower()} ride in, {b.status.lower()} ride home"
        else:
            parts = f"{a.status.lower()} morning, {b.status.lower()} afternoon"
        lines.append(f"{ICON[worst]} {d_.strftime('%a')}: {parts}")
    lines += ["",
              "Later days are a rough guide. We post a fresh check every weekday at 6:37am.",
              "Know someone who bikes to work? Send them this.",
              "",
              "#vancouvercycling #biketowork #bikevancouver #vancouver #pedalhour"]
    return "\n".join(lines)

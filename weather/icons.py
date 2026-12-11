"""Weather icons and rounded shapes, drawn with Pillow.

Everything is drawn at 4x size and scaled down, which gives smooth edges that
Tkinter's own canvas can't. One consistent style: filled shapes, soft colors.
Images are cached; keep the returned PhotoImage referenced while it's shown
(the cache does that).
"""
from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageTk

from . import models as M

SS = 4  # supersampling factor

SUN = (247, 197, 72, 255)
MOON = (226, 222, 204, 255)
CLOUD = (222, 229, 236, 255)
CLOUD_BACK = (150, 163, 177, 255)
CLOUD_DARK = (122, 134, 150, 255)
OVERCAST_FRONT = (186, 196, 207, 255)
RAIN = (111, 177, 255, 255)
SNOW = (240, 245, 250, 255)
BOLT = (250, 204, 72, 255)
FOG = (184, 194, 204, 255)

_cache: dict = {}


# ----------------------------------------------------------------- primitives
def _layer(n):
    return Image.new("RGBA", (n, n), (0, 0, 0, 0))


def _disc(d, cx, cy, r, fill):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)


def _line(d, x0, y0, x1, y1, w, fill):
    d.line((x0, y0, x1, y1), fill=fill, width=int(w))
    _disc(d, x0, y0, w / 2, fill)
    _disc(d, x1, y1, w / 2, fill)


def _sun(n, cx, cy, r, rays=True):
    img = _layer(n)
    d = ImageDraw.Draw(img)
    _disc(d, cx, cy, r * 0.56, SUN)
    if rays:
        for i in range(8):
            a = i * math.pi / 4
            _line(d, cx + math.cos(a) * r * 0.80, cy + math.sin(a) * r * 0.80,
                  cx + math.cos(a) * r * 1.02, cy + math.sin(a) * r * 1.02, r * 0.13, SUN)
    return img


def _moon(n, cx, cy, r):
    img = _layer(n)
    d = ImageDraw.Draw(img)
    _disc(d, cx, cy, r, MOON)
    cut = _layer(n)
    _disc(ImageDraw.Draw(cut), cx + r * 0.55, cy - r * 0.42, r * 0.86, (0, 0, 0, 255))
    alpha = ImageChops.subtract(img.getchannel("A"), cut.getchannel("A"))
    img.putalpha(alpha)
    return img


def _cloud(n, x, y, w, fill):
    """Cloud whose bounding box starts at (x, y) and is w wide (~0.62w tall)."""
    img = _layer(n)
    d = ImageDraw.Draw(img)
    h = w * 0.62
    _disc(d, x + w * 0.30, y + h * 0.62, w * 0.20, fill)
    _disc(d, x + w * 0.55, y + h * 0.45, w * 0.27, fill)
    _disc(d, x + w * 0.77, y + h * 0.66, w * 0.19, fill)
    d.rounded_rectangle((x + w * 0.10, y + h * 0.62, x + w * 0.96, y + h * 1.0),
                        radius=w * 0.19, fill=fill)
    return img


def _cut(back, front, gap):
    """Remove a thin outline around `front` from `back`, so shapes read as layered."""
    m = front.getchannel("A").filter(ImageFilter.MaxFilter(gap | 1))
    back.putalpha(ImageChops.subtract(back.getchannel("A"), m))
    return back


def _over(*layers):
    out = layers[0].copy()
    for l in layers[1:]:
        out.alpha_composite(l)
    return out


def _drops(n, x, y, w, count, length, fill, width):
    img = _layer(n)
    d = ImageDraw.Draw(img)
    step = w / count
    for i in range(count):
        x0 = x + step * (i + 0.5)
        yy = y + (step * 0.18 if i % 2 else 0)
        _line(d, x0, yy, x0 - length * 0.35, yy + length, width, fill)
    return img


def _flakes(n, x, y, w, count, r):
    img = _layer(n)
    d = ImageDraw.Draw(img)
    step = w / count
    for i in range(count):
        cx = x + step * (i + 0.5)
        cy = y + (r * 2.4 if i % 2 else 0) + r
        for k in range(3):
            a = k * math.pi / 3 + math.pi / 2
            _line(d, cx - math.cos(a) * r * 1.3, cy - math.sin(a) * r * 1.3,
                  cx + math.cos(a) * r * 1.3, cy + math.sin(a) * r * 1.3, r * 0.55, SNOW)
    return img


def _bolt(n, x, y, s):
    img = _layer(n)
    d = ImageDraw.Draw(img)
    pts = [(x + 0.55 * s, y), (x + 0.10 * s, y + 0.58 * s), (x + 0.45 * s, y + 0.58 * s),
           (x + 0.28 * s, y + 1.0 * s), (x + 0.90 * s, y + 0.38 * s), (x + 0.52 * s, y + 0.38 * s),
           (x + 0.72 * s, y)]
    d.polygon(pts, fill=BOLT)
    return img


# ---------------------------------------------------------------- composition
def _draw(kind: str, is_day: bool, n: int) -> Image.Image:
    u = n / 100.0  # design on a 100-unit grid
    gap = max(3, int(5 * u))

    def sky(cx, cy, r):
        return _sun(n, cx * u, cy * u, r * u) if is_day else _moon(n, cx * u, cy * u, r * 0.8 * u)

    if kind == M.CLEAR:
        return _sun(n, 50 * u, 50 * u, 40 * u) if is_day else _moon(n, 50 * u, 50 * u, 32 * u)

    if kind == M.PARTLY_CLOUDY:
        cloud = _cloud(n, 22 * u, 40 * u, 74 * u, CLOUD)
        return _over(_cut(sky(38, 38, 28), cloud, gap), cloud)

    if kind == M.CLOUDY:
        back = _cloud(n, 6 * u, 22 * u, 62 * u, CLOUD_BACK)
        front = _cloud(n, 22 * u, 38 * u, 74 * u, CLOUD)
        return _over(_cut(back, front, gap), front)

    if kind == M.OVERCAST:
        back = _cloud(n, 8 * u, 20 * u, 66 * u, CLOUD_DARK)
        front = _cloud(n, 18 * u, 36 * u, 78 * u, OVERCAST_FRONT)
        return _over(_cut(back, front, gap), front)

    if kind == M.FOG:
        cloud = _cloud(n, 14 * u, 10 * u, 72 * u, CLOUD_BACK)
        lines = _layer(n)
        d = ImageDraw.Draw(lines)
        for i, (a, b) in enumerate(((16, 84), (24, 76), (16, 70))):
            _line(d, a * u, (64 + i * 12) * u, b * u, (64 + i * 12) * u, 6 * u, FOG)
        return _over(_cut(cloud, lines, gap), lines)

    # precipitation: a cloud up top, something falling below
    dark = kind == M.THUNDER
    cloud = _cloud(n, 12 * u, 8 * u, 76 * u, CLOUD_DARK if dark else CLOUD)
    if kind == M.DRIZZLE:
        fall = _drops(n, 26 * u, 64 * u, 52 * u, 3, 12 * u, RAIN, 6 * u)
    elif kind == M.RAIN:
        fall = _drops(n, 24 * u, 62 * u, 56 * u, 3, 22 * u, RAIN, 7 * u)
    elif kind == M.HEAVY_RAIN:
        fall = _drops(n, 20 * u, 60 * u, 64 * u, 4, 28 * u, RAIN, 7 * u)
    elif kind == M.FREEZING_RAIN:
        fall = _over(_drops(n, 22 * u, 62 * u, 56 * u, 2, 20 * u, RAIN, 7 * u),
                     _flakes(n, 40 * u, 66 * u, 56 * u, 2, 5 * u))
    elif kind == M.SNOW:
        fall = _flakes(n, 22 * u, 64 * u, 58 * u, 3, 6 * u)
    elif kind == M.THUNDER:
        fall = _bolt(n, 34 * u, 52 * u, 40 * u)
    else:  # unknown
        return _cloud(n, 14 * u, 26 * u, 72 * u, CLOUD_BACK)
    return _over(_cut(cloud, fall, gap), fall)


def weather_icon(kind: str, is_day: bool, size: int) -> ImageTk.PhotoImage:
    key = ("w", kind, is_day, size)
    if key not in _cache:
        big = _draw(kind, is_day, size * SS)
        _cache[key] = ImageTk.PhotoImage(big.resize((size, size), Image.LANCZOS))
    return _cache[key]


# --------------------------------------------------------------- UI shapes
def rounded(w: int, h: int, r: int, fill, outline=None, width: int = 1) -> ImageTk.PhotoImage:
    key = ("r", w, h, r, fill, outline, width)
    if key not in _cache:
        img = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        box = (0, 0, w * SS - 1, h * SS - 1)
        if outline:
            d.rounded_rectangle(box, radius=r * SS, fill=outline)
            i = width * SS
            d.rounded_rectangle((i, i, w * SS - 1 - i, h * SS - 1 - i),
                                radius=max(1, (r - width) * SS), fill=fill)
        else:
            d.rounded_rectangle(box, radius=r * SS, fill=fill)
        _cache[key] = ImageTk.PhotoImage(img.resize((w, h), Image.LANCZOS))
    return _cache[key]


def glyph(name: str, size: int, color, filled: bool = False) -> ImageTk.PhotoImage:
    """Small UI glyphs: pin, gear, calendar, chevrons, plus, close, pencil, up, down."""
    key = ("g", name, size, color, filled)
    if key in _cache:
        return _cache[key]
    n = size * SS
    u = n / 24.0
    img = _layer(n)
    d = ImageDraw.Draw(img)
    w = 1.9 * u

    def ln(x0, y0, x1, y1, width=w):
        _line(d, x0 * u, y0 * u, x1 * u, y1 * u, width, color)

    if name == "pin":
        # push-pin, tilted 45 degrees
        # push-pin: upright when pinned, tilted when not
        pin = _layer(n)
        pd = ImageDraw.Draw(pin)
        pd.rounded_rectangle((8.5 * u, 2 * u, 15.5 * u, 4.6 * u), radius=1.2 * u, fill=color)
        pd.polygon([(9.6 * u, 4 * u), (14.4 * u, 4 * u), (15.6 * u, 11 * u), (8.4 * u, 11 * u)],
                   fill=color)
        pd.rounded_rectangle((5.5 * u, 10.4 * u, 18.5 * u, 13.4 * u), radius=1.5 * u, fill=color)
        _line(pd, 12 * u, 13 * u, 12 * u, 21.5 * u, 1.6 * u, color)
        img = pin if filled else pin.rotate(35, resample=Image.BICUBIC, center=(n / 2, n / 2))
    elif name == "gear":
        cx = cy = 12 * u
        for i in range(8):
            a = i * math.pi / 4
            _line(d, cx + math.cos(a) * 6 * u, cy + math.sin(a) * 6 * u,
                  cx + math.cos(a) * 9 * u, cy + math.sin(a) * 9 * u, 3.2 * u, color)
        _disc(d, cx, cy, 6.6 * u, color)
        _disc(d, cx, cy, 2.6 * u, (0, 0, 0, 0))
        hole = _layer(n)
        _disc(ImageDraw.Draw(hole), cx, cy, 2.8 * u, (0, 0, 0, 255))
        img.putalpha(ImageChops.subtract(img.getchannel("A"), hole.getchannel("A")))
    elif name == "calendar":
        d.rounded_rectangle((4 * u, 5 * u, 20 * u, 20 * u), radius=2.5 * u,
                            outline=color, width=int(w))
        ln(4.5, 10, 19.5, 10)
        ln(8.5, 3, 8.5, 6.5)
        ln(15.5, 3, 15.5, 6.5)
    elif name == "left":
        ln(15, 5, 8, 12)
        ln(8, 12, 15, 19)
    elif name == "right":
        ln(9, 5, 16, 12)
        ln(16, 12, 9, 19)
    elif name == "up":
        ln(6, 15, 12, 9)
        ln(12, 9, 18, 15)
    elif name == "down":
        ln(6, 9, 12, 15)
        ln(12, 15, 18, 9)
    elif name == "plus":
        ln(12, 5, 12, 19)
        ln(5, 12, 19, 12)
    elif name == "close":
        ln(6.5, 6.5, 17.5, 17.5)
        ln(17.5, 6.5, 6.5, 17.5)
    elif name == "pencil":
        ln(6, 18, 17, 7, 3 * u)
        ln(5, 19, 6.2, 17.8, 2 * u)
    elif name == "search":
        d.ellipse((4 * u, 4 * u, 16 * u, 16 * u), outline=color, width=int(w))
        ln(15, 15, 20, 20)
    _cache[key] = ImageTk.PhotoImage(img.resize((size, size), Image.LANCZOS))
    return _cache[key]


def preview_sheet(size: int = 96) -> Image.Image:
    """All weather icons side by side (for checking the set; not used by the app)."""
    kinds = [k for k in M.KINDS]
    sheet = Image.new("RGBA", (size * len(kinds), size * 2), (24, 30, 38, 255))
    for row, day in enumerate((True, False)):
        for i, k in enumerate(kinds):
            icon = _draw(k, day, size * SS).resize((size, size), Image.LANCZOS)
            sheet.alpha_composite(icon, (i * size, row * size))
    return sheet

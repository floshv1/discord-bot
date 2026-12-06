"""Limited-edition artwork drawn by the bot: scenes (profile backgrounds) and frame effects.

Each limited edition names one scene and one effect (catalogue: SCENES, FrameStyle.effect). Scenes are
drawn once at 1080×1350 with a fixed seed, then cropped to the requested size and cached. Effects are
drawn around an avatar disc at 4× and reduced, so they stay sharp from the podium to the profile.
Design: docs/grande-maj/02-lot3a-scenes-design.md.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageOps

W, H = 1080, 1350
RGB = tuple[int, int, int]


# --- shapes ----------------------------------------------------------------------------------


def _gradient(top: RGB, bottom: RGB) -> Image.Image:
    column = Image.new("RGB", (1, H))
    for y in range(H):
        t = y / (H - 1)
        column.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom, strict=True)))
    return column.resize((W, H)).convert("RGBA")


def _layer(size: tuple[int, int] = (W, H)) -> Image.Image:
    return Image.new("RGBA", size, (0, 0, 0, 0))


def _heart(cx: float, cy: float, s: float, rot: float = 0.0) -> list[tuple[float, float]]:
    pts = []
    for i in range(60):
        t = 2 * math.pi * i / 60
        x = 16 * math.sin(t) ** 3
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append(
            (
                cx + (x * math.cos(rot) - y * math.sin(rot)) * s / 16,
                cy + (x * math.sin(rot) + y * math.cos(rot)) * s / 16,
            )
        )
    return pts


def _snowflake(d: ImageDraw.ImageDraw, cx: float, cy: float, r: float, fill, width: int) -> None:
    for k in range(6):
        a = k * math.pi / 3
        d.line((cx, cy, cx + r * math.cos(a), cy + r * math.sin(a)), fill=fill, width=width)
        for f in (0.45, 0.7):
            bx, by = cx + r * f * math.cos(a), cy + r * f * math.sin(a)
            for s in (-1, 1):
                b = a + s * math.pi / 4
                d.line((bx, by, bx + r * 0.28 * math.cos(b), by + r * 0.28 * math.sin(b)), fill=fill, width=width)


def _bat(cx: float, cy: float, s: float) -> list[tuple[float, float]]:
    half = [(0, -0.2), (0.25, -0.45), (0.45, -0.3), (0.7, -0.55), (1.0, -0.2), (0.8, -0.15), (0.65, 0.05),
            (0.45, -0.05), (0.3, 0.15), (0.12, 0.0), (0, 0.2)]  # fmt: skip
    full = half + [(-x, y) for x, y in reversed(half)]
    return [(cx + x * s, cy + y * s) for x, y in full]


def _star(cx: float, cy: float, s: float) -> list[tuple[float, float]]:
    pts = []
    for j in range(10):
        b = -math.pi / 2 + j * math.pi / 5
        r = s if j % 2 == 0 else s * 0.45
        pts.append((cx + r * math.cos(b), cy + r * math.sin(b)))
    return pts


# --- scenes ----------------------------------------------------------------------------------


def _noel(rng: random.Random) -> Image.Image:
    img = _gradient((8, 20, 48), (30, 62, 110))
    d = ImageDraw.Draw(img)
    for _ in range(120):
        x, y = rng.randrange(W), rng.randrange(H // 2)
        d.ellipse((x, y, x + 2, y + 2), fill=(255, 255, 255, 180))
    far = _layer()
    fd = ImageDraw.Draw(far)
    for _ in range(40):
        _snowflake(fd, rng.randrange(W), rng.randrange(H), rng.randrange(14, 30), (220, 235, 255, 110), 3)
    img.alpha_composite(far.filter(ImageFilter.GaussianBlur(3)))
    for x0, h in ((80, 420), (230, 330), (900, 460), (1010, 300), (760, 280)):  # pines
        for k in range(4):
            w, y = h * (0.55 - k * 0.1), H - 230 - k * h * 0.22
            d.polygon([(x0 - w / 2, y), (x0 + w / 2, y), (x0, y - h * 0.35)], fill=(10, 40, 38))
    d.ellipse((-300, H - 300, 700, H + 300), fill=(225, 235, 248))
    d.ellipse((400, H - 250, 1500, H + 350), fill=(205, 220, 240))
    near = _layer()
    nd = ImageDraw.Draw(near)
    for _ in range(14):
        _snowflake(nd, rng.randrange(W), rng.randrange(H - 300), rng.randrange(34, 60), (255, 255, 255, 230), 5)
    img.alpha_composite(near)
    return img


def _valentin(rng: random.Random) -> Image.Image:
    img = _gradient((40, 8, 40), (170, 28, 86))
    for blur, n, (lo, hi), alpha in ((12, 7, (110, 190), 60), (0, 12, (26, 60), 210)):
        lay = _layer()
        d = ImageDraw.Draw(lay)
        for _ in range(n):
            col = rng.choice(((255, 90, 140), (255, 160, 190), (230, 40, 90)))
            s = rng.randrange(lo, hi)
            d.polygon(_heart(rng.randrange(W), rng.randrange(H), s, rng.uniform(-0.4, 0.4)), fill=(*col, alpha))
        img.alpha_composite(lay.filter(ImageFilter.GaussianBlur(blur)) if blur else lay)
    return img


def _ete(rng: random.Random) -> Image.Image:
    img = _gradient((255, 120, 90), (255, 200, 120))
    glow = _layer()
    ImageDraw.Draw(glow).ellipse((340, 600, 740, 1000), fill=(255, 240, 180, 200))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(60)))
    d = ImageDraw.Draw(img)
    d.ellipse((420, 680, 660, 920), fill=(255, 236, 160))
    sea = H - 520
    d.rectangle((0, sea, W, H), fill=(40, 110, 160))
    for k in range(22):
        y, amp = sea + 12 + k * 22, 6 + k * 0.6
        pts = [(x, y + amp * math.sin(x / 40 + k)) for x in range(0, W + 20, 20)]
        d.line(pts, fill=(255, 220, 170) if k < 5 else (70, 150, 200), width=3)
    for k in range(8):  # the sun on the water
        y, w = sea + 20 + k * 40, 160 - k * 15
        d.rounded_rectangle((W / 2 - w, y, W / 2 + w, y + 8), 4, fill=(255, 230, 160))
    d.line([(930, H), (900, 900), (880, 760)], fill=(40, 25, 30), width=26, joint="curve")  # palm
    for a in (-160, -120, -60, -20, 20):
        r = math.radians(a)
        d.line([(880, 760), (880 + 200 * math.cos(r), 820 + 90 * math.sin(r))], fill=(40, 25, 30), width=22)
    return img


def _halloween(rng: random.Random) -> Image.Image:
    img = _gradient((20, 8, 40), (110, 40, 20))
    glow = _layer()
    ImageDraw.Draw(glow).ellipse((560, 120, 960, 520), fill=(255, 220, 150, 160))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(50)))
    d = ImageDraw.Draw(img)
    d.ellipse((620, 180, 900, 460), fill=(250, 230, 180))
    for _ in range(9):
        d.polygon(_bat(rng.randrange(80, W - 80), rng.randrange(120, 700), rng.randrange(30, 70)), fill=(15, 8, 20))
    d.ellipse((-200, H - 330, 800, H + 300), fill=(18, 10, 22))
    d.ellipse((500, H - 260, 1400, H + 300), fill=(25, 12, 28))
    d.line([(160, H - 250), (180, 820), (120, 700)], fill=(18, 10, 22), width=24)  # dead tree
    d.line([(178, 900), (280, 780), (330, 790)], fill=(18, 10, 22), width=14)
    for cx, cy, r in ((420, H - 210, 70), (560, H - 175, 50), (820, H - 160, 85)):  # pumpkins
        for k in (-0.5, 0.5, 0):
            d.ellipse((cx + k * r * 0.7 - r * 0.6, cy - r * 0.8, cx + k * r * 0.7 + r * 0.6, cy + r * 0.8),
                      fill=(240, 120, 20), outline=(190, 80, 10), width=4)  # fmt: skip
        d.rectangle((cx - 6, cy - r * 0.95, cx + 6, cy - r * 0.7), fill=(60, 90, 30))
        for s in (-1, 1):
            d.polygon([(cx + s * r * 0.45, cy - 10), (cx + s * r * 0.2, cy - 10), (cx + s * r * 0.32, cy - 30)],
                      fill=(255, 220, 80))  # fmt: skip
        d.chord((cx - r * 0.5, cy - r * 0.2, cx + r * 0.5, cy + r * 0.45), 0, 180, fill=(255, 220, 80))
    return img


def _nouvel_an(rng: random.Random) -> Image.Image:
    img = _gradient((6, 10, 30), (30, 20, 70))
    d = ImageDraw.Draw(img)
    for _ in range(150):
        x, y = rng.randrange(W), rng.randrange(H)
        d.ellipse((x, y, x + 2, y + 2), fill=(255, 255, 255, 160))
    bursts = _layer()
    bd = ImageDraw.Draw(bursts)
    for cx, cy, r, col in ((280, 360, 210, (255, 90, 120)), (790, 300, 250, (90, 200, 255)),
                           (560, 760, 190, (255, 210, 90)), (180, 900, 140, (170, 110, 255)),
                           (900, 820, 150, (120, 255, 170))):  # fmt: skip
        for k in range(48):
            a = 2 * math.pi * k / 48 + rng.uniform(-0.03, 0.03)
            rr = r * rng.uniform(0.75, 1.0)
            for j in range(6):
                f, s = 0.3 + j * 0.13, 2 + j * 0.8
                x, y = cx + rr * f * math.cos(a), cy + rr * f * math.sin(a) + j * j * 1.5
                bd.ellipse((x - s, y - s, x + s, y + s), fill=(*col, 60 + j * 32))
    img.alpha_composite(bursts.filter(ImageFilter.GaussianBlur(6)))
    img.alpha_composite(bursts)
    x = 0
    while x < W:  # city skyline with lit windows
        w, h = rng.randrange(50, 120), rng.randrange(90, 260)
        d.rectangle((x, H - h, x + w, H), fill=(8, 8, 20))
        for wy in range(H - h + 15, H - 10, 24):
            for wx in range(x + 10, x + w - 10, 20):
                if rng.random() < 0.35:
                    d.rectangle((wx, wy, wx + 8, wy + 10), fill=(255, 210, 120))
        x += w + 4
    return img


def _worlds(rng: random.Random) -> Image.Image:
    img = _gradient((6, 8, 22), (14, 24, 52))
    rays = _layer()
    rd = ImageDraw.Draw(rays)
    for k in range(9):
        a = math.radians(-160 + k * 17.5)
        rd.polygon([(W / 2, H + 50), (W / 2 + 1800 * math.cos(a - 0.04), H + 50 + 1800 * math.sin(a - 0.04)),
                    (W / 2 + 1800 * math.cos(a + 0.04), H + 50 + 1800 * math.sin(a + 0.04))],
                   fill=(120, 170, 255, 50))  # fmt: skip
    img.alpha_composite(rays.filter(ImageFilter.GaussianBlur(18)))
    dust = _layer()
    dd = ImageDraw.Draw(dust)
    for _ in range(260):
        x, y, s = rng.randrange(W), rng.randrange(H), rng.choice((2, 2, 3, 5))
        dd.ellipse((x, y, x + s, y + s), fill=(255, 215, 120, rng.randrange(100, 255)))
    img.alpha_composite(dust)
    d = ImageDraw.Draw(img)
    d.rectangle((0, H - 160, W, H), fill=(10, 12, 26))
    d.polygon([(W / 2 - 200, H - 160), (W / 2 + 200, H - 160), (W / 2 + 280, H - 100), (W / 2 - 280, H - 100)],
              fill=(30, 36, 70))  # fmt: skip
    return img


_SCENES: dict[str, Callable[[random.Random], Image.Image]] = {
    "nouvel_an": _nouvel_an,
    "valentin": _valentin,
    "ete": _ete,
    "halloween": _halloween,
    "worlds": _worlds,
    "noel": _noel,
}
SCENE_KEYS = tuple(_SCENES)


@lru_cache(maxsize=8)
def _scene_full(key: str) -> Image.Image:
    return _SCENES[key](random.Random(key)).convert("RGB")


@lru_cache(maxsize=32)
def _scene_sized(key: str, size: tuple[int, int]) -> Image.Image:
    return ImageOps.fit(_scene_full(key), size, Image.Resampling.LANCZOS)


def scene(key: str, size: tuple[int, int]) -> Image.Image | None:
    """The edition's scene at `size` (cropped to fill), a fresh copy; None for an unknown key."""
    if key not in _SCENES:
        return None
    return _scene_sized(key, tuple(size)).copy()


def clear_cache() -> None:
    _scene_full.cache_clear()
    _scene_sized.cache_clear()
    _effect_layer.cache_clear()


# --- frame effects ---------------------------------------------------------------------------
# Drawn for a disc of radius r on a 4× canvas; `u` scales the reference 300 px design to the disc.

SS = 4
PAD = 0.6  # room around the disc, as a share of its size: effect + glow stay inside


def _at(c: float, radius: float, angle: float) -> tuple[float, float]:
    return c + radius * math.cos(angle), c + radius * math.sin(angle)


def _ring(d: ImageDraw.ImageDraw, c: float, r: float, w: float, col) -> None:
    d.ellipse((c - r - w, c - r - w, c + r + w, c + r + w), outline=col, width=max(1, round(w * 2)))


def _flammes(d, c, r, u, rng):
    for col, scale in (((200, 30, 10), 1.0), ((255, 120, 20), 0.75), ((255, 220, 80), 0.45)):
        for k in range(26):
            a = 2 * math.pi * k / 26 + rng.uniform(-0.05, 0.05)
            length, base, w = (32 + rng.randrange(0, 34)) * u * scale, r + 6 * u, 0.16
            pts = [
                _at(c, base, a - w),
                _at(c, base + length * 0.5, a - w * 0.3),
                _at(c, base + length, a + 0.12),
                _at(c, base + length * 0.45, a + w * 0.9),
                _at(c, base, a + w),
            ]
            d.polygon(pts, fill=col)
    _ring(d, c, r, 7 * u, (255, 110, 20))
    return (255, 90, 0)


def _givre(d, c, r, u, rng):
    for k in range(12):
        a = 2 * math.pi * k / 12
        length, b = (38 if k % 2 == 0 else 24) * u, r + 8 * u
        x0, y0 = c + b * math.cos(a), c + b * math.sin(a)
        n = (7 * u * math.cos(a + math.pi / 2), 7 * u * math.sin(a + math.pi / 2))
        d.polygon([(x0 + n[0], y0 + n[1]), (c + (b + length) * math.cos(a), c + (b + length) * math.sin(a)),
                   (x0 - n[0], y0 - n[1])], fill=(200, 235, 255))  # fmt: skip
    for k in range(6):
        a = 2 * math.pi * k / 6 + 0.26
        _snowflake(d, c + (r + 34 * u) * math.cos(a), c + (r + 34 * u) * math.sin(a), 16 * u, (255, 255, 255),
                   max(1, round(2 * u)))  # fmt: skip
    _ring(d, c, r, 8 * u, (170, 220, 255))
    _ring(d, c, r + 3 * u, 2 * u, (255, 255, 255))
    return (140, 210, 255)


def _coeurs(d, c, r, u, rng):
    _ring(d, c, r, 8 * u, (230, 50, 110))
    for k in range(14):
        a = 2 * math.pi * k / 14
        s = (24 if k % 2 == 0 else 15) * u
        rr = r + 10 * u + s * 0.4
        d.polygon(_heart(c + rr * math.cos(a), c + rr * math.sin(a), s, a + math.pi / 2),
                  fill=(255, 120, 160) if k % 2 else (240, 40, 100))  # fmt: skip
    return (255, 80, 140)


def _soleil(d, c, r, u, rng):
    for k in range(24):
        a, w = 2 * math.pi * k / 24, 0.09
        length, b = (44 if k % 2 == 0 else 26) * u, r + 6 * u
        d.polygon([(c + b * math.cos(a - w), c + b * math.sin(a - w)),
                   (c + (b + length) * math.cos(a), c + (b + length) * math.sin(a)),
                   (c + b * math.cos(a + w), c + b * math.sin(a + w))],
                  fill=(255, 190, 40) if k % 2 == 0 else (255, 230, 120))  # fmt: skip
    _ring(d, c, r, 9 * u, (255, 170, 30))
    return (255, 180, 60)


def _toiles(d, c, r, u, rng):
    _ring(d, c, r, 6 * u, (130, 60, 200))
    web = (230, 230, 240)
    angles = [-math.pi / 2 + k * math.pi / 14 for k in range(8)]
    for a in angles:  # a cobweb on the top-right of the ring
        d.line([_at(c, r, a), _at(c, r + 60 * u, a)], fill=web, width=max(1, round(1.5 * u)))
    for j in range(1, 4):
        rr = r + j * 16 * u
        d.line([(c + rr * math.cos(a), c + rr * math.sin(a)) for a in angles], fill=web, width=max(1, round(1.5 * u)))
    for k in range(5):  # bats along the bottom
        a = math.pi / 2 + (k - 2) * 0.55
        d.polygon(_bat(c + (r + 34 * u) * math.cos(a), c + (r + 34 * u) * math.sin(a), 34 * u), fill=(30, 12, 40))
    return (160, 80, 255)


def _etoiles(d, c, r, u, rng):
    _ring(d, c, r, 7 * u, (230, 185, 60))
    _ring(d, c, r + 12 * u, 2 * u, (230, 185, 60))
    for k in range(10):
        a = 2 * math.pi * k / 10 - math.pi / 2
        s = (18 if k == 0 else 11) * u
        d.polygon(_star(c + (r + 32 * u) * math.cos(a), c + (r + 32 * u) * math.sin(a), s), fill=(255, 225, 120))
    return (255, 200, 80)


_EFFECTS = {
    "flammes": _flammes,
    "coeurs": _coeurs,
    "soleil": _soleil,
    "toiles": _toiles,
    "etoiles": _etoiles,
    "givre": _givre,
}
EFFECT_KEYS = tuple(_EFFECTS)


@lru_cache(maxsize=64)
def _effect_layer(key: str, size: int) -> Image.Image:
    pad = round(size * PAD)
    full = (size + 2 * pad) * SS
    lay = Image.new("RGBA", (full, full), (0, 0, 0, 0))
    r = size * SS / 2
    glow_col = _EFFECTS[key](ImageDraw.Draw(lay), full / 2, r, r / 150, random.Random(key))
    glow = Image.new("RGBA", lay.size, (*glow_col, 0))
    glow.putalpha(
        lay.getchannel("A").filter(ImageFilter.GaussianBlur(r / 9)).point([min(255, int(v * 1.6)) for v in range(256)])
    )
    out = Image.alpha_composite(glow, lay)
    return out.resize((size + 2 * pad, size + 2 * pad), Image.Resampling.LANCZOS)


def effect_frame(disc: Image.Image, key: str) -> Image.Image | None:
    """The disc framed by the effect, centred on a transparent square; None for an unknown effect."""
    if key not in _EFFECTS:
        return None
    out = _effect_layer(key, disc.width).copy()
    offset = (out.width - disc.width) // 2
    out.alpha_composite(disc, (offset, offset))
    return out

"""The drawing kit every bot image shares: fonts, gradients, translucent panels, avatars, bars.

Pure Pillow, no Discord. One place for the frame, title and colour a member buys, so a purchase
shows on every image the bot draws, not just the one it was bought for.
"""

from __future__ import annotations

import io
import unicodedata
from collections.abc import Sequence
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

RGB = tuple[int, int, int]
RGBA = tuple[int, int, int, int]

REGULAR = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "DejaVuSans.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
)
BOLD = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    *REGULAR,
)
TEXT: RGB = (247, 245, 240)
# Avatar fallbacks: a stable colour per name, so the same member always gets the same disc.
AVATAR_FILLS: tuple[RGB, ...] = (
    (88, 101, 242),
    (196, 54, 116),
    (20, 160, 152),
    (230, 98, 64),
    (80, 120, 220),
    (120, 40, 160),
)


@lru_cache(maxsize=64)
def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in BOLD if bold else REGULAR:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def clean_text(text: str) -> str:
    """Drop emoji and invisible joiners: the bundled fonts would draw a box for each."""
    kept = [
        ch
        for ch in text
        if ord(ch) <= 0xFFFF and unicodedata.category(ch) not in ("So", "Cs", "Co", "Cn", "Mn", "Cf") or ch in "★☆♥"
    ]
    return " ".join("".join(kept).split())


@lru_cache(maxsize=4096)
def can_draw(ch: str) -> bool:
    """Whether the font has this character, rather than the box it prints for the ones it lacks."""
    if ch.isspace():
        return True
    f = font(32, True)
    glyph, missing = f.getmask(ch), f.getmask("\uffff")  # U+FFFF is never a character
    return glyph.size != missing.size or bytes(glyph) != bytes(missing)


def fit_text(
    draw: ImageDraw.ImageDraw, text: str, max_width: int, size: int, bold: bool = True, min_size: int = 16
) -> tuple[str, ImageFont.FreeTypeFont | ImageFont.ImageFont]:
    """`text` and a font that keep it within `max_width`: shrink down to `min_size`, then cut with "…"."""
    while True:
        f = font(size, bold)
        if draw.textlength(text, font=f) <= max_width or size <= min_size:
            break
        size -= 2
    if draw.textlength(text, font=f) > max_width:
        while text and draw.textlength(text + "…", font=f) > max_width:
            text = text[:-1]
        text = text.rstrip() + "…"
    return text, f


def gradient(top: RGB, bottom: RGB, size: tuple[int, int] = (1080, 1350)) -> Image.Image:
    width, height = size
    column = Image.new("RGB", (1, height))
    for y in range(height):
        t = y / max(1, height - 1)
        column.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom, strict=True)))
    return column.resize((width, height)).convert("RGBA")


def rounded(
    img: Image.Image,
    box: tuple[int, int, int, int],
    fill: RGB | RGBA | None,
    radius: int = 24,
    outline: RGB | None = None,
    width: int = 0,
) -> None:
    """A rounded panel. A 4-component fill is blended over what is there, never pasted onto it:
    ImageDraw on an RGBA image replaces the pixels, so a 40-alpha white would come out opaque white."""
    if fill is not None and len(fill) == 4:
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).rounded_rectangle(box, radius=radius, fill=fill)
        img.alpha_composite(layer)
        fill = None
    if fill is not None or outline is not None:
        ImageDraw.Draw(img).rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def progress_bar(img: Image.Image, x: int, y: int, w: int, h: int, fraction: float, color: RGB) -> None:
    rounded(img, (x, y, x + w, y + h), (42, 44, 54), h // 2)
    filled = round(w * min(1.0, max(0.0, fraction)))
    if filled > 0:
        rounded(img, (x, y, x + max(h, filled), y + h), color, h // 2)


def chip(img: Image.Image, x: int, y: int, text: str, fg: RGB, bg: RGB | RGBA, size: int = 28) -> int:
    """A pill of text; returns where the next one starts."""
    f = font(size, True)
    text = clean_text(text)
    w = int(ImageDraw.Draw(img).textlength(text, font=f)) + 48
    rounded(img, (x, y, x + w, y + size * 2 + 4), bg, size + 2)
    ImageDraw.Draw(img).text((x + 24, y + size + 2), text, font=f, fill=fg, anchor="lm")
    return x + w + 16


def initials(name: str) -> str:
    words = [w for w in clean_text(name).replace("_", " ").replace("-", " ").split() if w]
    return words[0][0].upper() if words else "?"


def avatar_disc(avatar: bytes | None, size: int, name: str, frame: RGB | None = None) -> Image.Image:
    """A round avatar, or an initial on a coloured disc when there is none or it is broken.
    With `frame`, a ring of that colour around it (the image grows by the ring's width)."""
    face: Image.Image | None = None
    if avatar:
        try:
            with Image.open(io.BytesIO(avatar)) as raw:
                face = raw.convert("RGB").resize((size, size), Image.Resampling.LANCZOS)
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
            face = None
    if face is None:
        face = Image.new("RGB", (size, size), AVATAR_FILLS[sum(map(ord, name)) % len(AVATAR_FILLS)])
        ImageDraw.Draw(face).text(
            (size / 2, size / 2), initials(name), fill=TEXT, font=font(int(size * 0.45), True), anchor="mm"
        )
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    if frame is None:
        disc = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        disc.paste(face, (0, 0), mask)
        return disc
    ring = max(4, size // 16)
    gap = max(2, ring // 2)
    outer = size + 2 * (ring + gap)
    disc = Image.new("RGBA", (outer, outer), (0, 0, 0, 0))
    draw = ImageDraw.Draw(disc)
    draw.ellipse((0, 0, outer - 1, outer - 1), fill=frame)
    draw.ellipse((ring, ring, outer - 1 - ring, outer - 1 - ring), fill=(20, 21, 26))
    disc.paste(face, (ring + gap, ring + gap), mask)
    return disc


def splash_background(splash: bytes | None, base: RGB, size: tuple[int, int] = (1080, 1350)) -> Image.Image:
    """A champion splash on the top half, fading into `base` so the text below stays readable."""
    width, height = size
    img = Image.new("RGBA", size, (*base, 255))
    art: Image.Image | None = None
    if splash:
        try:
            with Image.open(io.BytesIO(splash)) as raw:
                art = ImageOps.fit(raw.convert("RGB"), (width, int(height * 0.48)), centering=(0.5, 0.3))
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
            art = None
    if art is None:
        return img
    img.paste(art, (0, 0))
    start, span = int(height * 0.13), int(height * 0.31)
    fade = Image.new("L", (1, height))
    for y in range(height):
        fade.putpixel((0, y), 0 if y < start else min(255, int((y - start) / span * 255)))
    shade = Image.new("RGBA", size, (*base, 255))
    shade.putalpha(fade.resize(size))
    img.alpha_composite(shade)
    return img


def to_png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()


def _ring_color(colors: Sequence[RGB], t: float) -> RGB:
    """Colour at fraction `t` (0 = top, clockwise) of a looping gradient through `colors`."""
    if len(colors) == 1:
        return colors[0]
    pos = t * len(colors)
    i = int(pos) % len(colors)
    a, b, f = colors[i], colors[(i + 1) % len(colors)], pos - int(pos)
    return tuple(round(x + (y - x) * f) for x, y in zip(a, b, strict=True))  # type: ignore[return-value]


def styled_frame(
    disc: Image.Image, colors: Sequence[RGB], glow: bool = False, effect: str | None = None
) -> Image.Image:
    """A bought frame around an avatar disc (one made without `frame`): a ring whose colour turns
    around the avatar, with a soft halo for the glowing ones. The image grows by ring and halo.
    A limited-edition `effect` (flames, frost…) replaces the ring; an unknown one falls back to it."""
    if effect:
        from bot.render import editions  # local: editions is a sibling module of the kit

        framed = editions.effect_frame(disc, effect)
        if framed is not None:
            return framed
    size = disc.width
    ring, gap = max(6, size // 14), max(3, size // 40)
    halo = max(10, size // 8) if glow else 0
    inner = size + 2 * gap
    outer = inner + 2 * ring
    full = outer + 2 * halo
    ring_img = Image.new("RGBA", (full, full), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ring_img)
    box = (halo, halo, halo + outer - 1, halo + outer - 1)
    steps = 180
    for k in range(steps):  # pie slices from the top, clockwise
        start = -90 + 360 * k / steps
        draw.pieslice(box, start, start + 360 / steps + 1, fill=(*_ring_color(colors, k / steps), 255))
    hole = Image.new("L", (full, full), 255)
    ImageDraw.Draw(hole).ellipse((halo + ring, halo + ring, halo + ring + inner - 1, halo + ring + inner - 1), fill=0)
    ring_img.putalpha(Image.composite(ring_img.getchannel("A"), Image.new("L", (full, full), 0), hole))
    out = Image.new("RGBA", (full, full), (0, 0, 0, 0))
    if glow:
        out.alpha_composite(ring_img.filter(ImageFilter.GaussianBlur(halo / 2)))
    out.alpha_composite(ring_img)
    offset = halo + ring + gap
    out.alpha_composite(disc, (offset, offset))
    return out


def title_ribbon(img: Image.Image, center_x: int, y: int, text: str, accent: RGB, size: int = 30) -> None:
    """A bought title, as a translucent pill in the accent colour, centred on `center_x`."""
    text = clean_text(text)
    if not text:
        return
    f = font(size, True)
    w = int(ImageDraw.Draw(img).textlength(text, font=f)) + 56
    h = size * 2
    rounded(img, (center_x - w // 2, y, center_x + w // 2, y + h), (*accent, 70), h // 2)
    ImageDraw.Draw(img).text((center_x, y + h // 2), text, font=f, fill=TEXT, anchor="mm")


def badge_row(
    img: Image.Image, center_x: int, y: int, labels: Sequence[str], accent: RGB, max_width: int = 920
) -> list[tuple[int, int, int, int]]:
    """Up to five badges as pills centred on one row, the text shrinking until the row fits.
    Text only: the fonts have no emoji. Returns each pill's box."""
    labels = [clean_text(label) for label in labels if clean_text(label)]
    if not labels:
        return []
    draw = ImageDraw.Draw(img)
    size, gap = 26, 12
    while True:
        f = font(size, True)
        widths = [int(draw.textlength(label, font=f)) + 36 for label in labels]
        total = sum(widths) + gap * (len(labels) - 1)
        if total <= max_width or size <= 14:
            break
        size -= 2
    if total > max_width:  # even the smallest size is too wide: cut every label to its share
        share = (max_width - gap * (len(labels) - 1)) // len(labels) - 36
        cut = []
        for label in labels:
            while label and draw.textlength(label + "…", font=f) > share:
                label = label[:-1]
            cut.append(label + "…")
        labels = cut
        widths = [int(draw.textlength(label, font=f)) + 36 for label in labels]
        total = sum(widths) + gap * (len(labels) - 1)
    x, h = center_x - total // 2, size * 2
    boxes = []
    for label, w in zip(labels, widths, strict=True):
        box = (x, y, x + w, y + h)
        rounded(img, box, (*accent, 90), h // 2)
        draw.text((x + w // 2, y + h // 2), label, font=f, fill=TEXT, anchor="mm")
        boxes.append(box)
        x += w + gap
    return boxes

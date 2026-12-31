"""One member, drawn the same way on every image: framed avatar, coloured name, title pill.

Pure Pillow, no Discord: `bot/cogs/shop/faces.py` builds the `Look`. A new frame or edition added to
the shop shows on every image that goes through here.
"""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageDraw

from bot.render import core
from bot.render.core import RGB


@dataclass(frozen=True)
class Look:
    name: str
    avatar: bytes | None = None
    frame_colors: tuple[RGB, ...] = ()
    frame_glow: bool = False
    frame_effect: str | None = None
    title: str | None = None
    name_color: RGB | None = None


def _trimmed(img: Image.Image) -> Image.Image:
    """The centred square that holds what is visible: effects come with wide empty margins, which would
    leave a tiny face once fitted in a small box."""
    visible = img.getchannel("A").point([255 if a > 16 else 0 for a in range(256)]).getbbox()
    if visible is None:
        return img
    size = img.width
    margin = min(visible[0], visible[1], size - visible[2], size - visible[3])
    return img.crop((margin, margin, size - margin, size - margin))


def framed_avatar(look: Look, box: int) -> Image.Image:
    """The avatar and its frame in a square of exactly `box` px, whatever the frame: rings, halos and
    edition effects have different margins, and rows must not move from one member to the next."""
    if not look.frame_colors:
        return core.avatar_disc(look.avatar, box, look.name)
    # Drawn large then reduced: a ring drawn at 28 px would be a few jagged pixels.
    disc = core.avatar_disc(look.avatar, max(2 * box, 160), look.name)
    framed = core.styled_frame(disc, look.frame_colors, look.frame_glow, look.frame_effect)
    return _trimmed(framed).resize((box, box), Image.Resampling.LANCZOS)


def name_fill(look: Look) -> RGB:
    return look.name_color or core.TEXT


def pill(img: Image.Image, x: int, y: int, text: str, accent: RGB, size: int = 20, align: str = "left") -> int:
    """A translucent pill whose left edge (or right edge, with `align="right"`) is at `x`.
    Returns its width, 0 when nothing is left of the text to draw."""
    text = core.clean_text(text)
    if not text:
        return 0
    f = core.font(size, True)
    width = int(ImageDraw.Draw(img).textlength(text, font=f)) + round(size * 1.4)
    height = round(size * 1.8)
    left = x - width if align == "right" else x
    core.rounded(img, (left, y, left + width - 1, y + height), (*accent, 80), height // 2)
    ImageDraw.Draw(img).text((left + width // 2, y + height // 2), text, font=f, fill=core.TEXT, anchor="mm")
    return width

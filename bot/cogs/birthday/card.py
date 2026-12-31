"""The birthday card: the member with everything they bought, their age, and the gift when it was paid."""

from __future__ import annotations

from PIL import Image, ImageDraw

from bot import render
from bot.render import RGB
from bot.render.member import Look, framed_avatar, name_fill

SIZE = 1080
CENTRE = SIZE // 2
TOP: RGB = (74, 38, 104)
BOTTOM: RGB = (24, 20, 36)
GOLD: RGB = (255, 206, 92)
MUTED: RGB = (206, 200, 220)
AVATAR_BOX, AVATAR_TOP = 380, 190
# Confetti: x, y, radius, colour. Few and away from the texts: the member is the subject.
CONFETTI: tuple[tuple[int, int, int, RGB], ...] = (
    (130, 250, 14, GOLD),
    (210, 430, 9, (159, 230, 255)),
    (110, 540, 11, (255, 122, 217)),
    (950, 230, 12, (159, 230, 255)),
    (870, 410, 9, GOLD),
    (975, 520, 14, (62, 207, 142)),
)


def years(age: int) -> str:
    return f"{age} an{'s' if age > 1 else ''}"


def render_birthday(look: Look, age: int, gift: int | None) -> bytes:
    img: Image.Image = render.gradient(TOP, BOTTOM, (SIZE, SIZE))
    draw = ImageDraw.Draw(img)
    for x, y, r, colour in CONFETTI:
        draw.ellipse((x - r, y - r, x + r, y + r), fill=colour)
    draw.text((CENTRE, 110), "JOYEUX ANNIVERSAIRE", font=render.font(58, True), fill=render.TEXT, anchor="mm")
    img.alpha_composite(framed_avatar(look, AVATAR_BOX), (CENTRE - AVATAR_BOX // 2, AVATAR_TOP))
    name, font = render.fit_text(draw, render.clean_text(look.name) or "?", SIZE - 160, 92, min_size=44)
    draw.text((CENTRE, 660), name, font=font, fill=name_fill(look), anchor="mm")
    title = render.clean_text(look.title or "")
    if title:
        render.title_ribbon(img, CENTRE, 730, title, look.name_color or MUTED, 36)
    draw = ImageDraw.Draw(img)
    draw.text((CENTRE, 875 if title else 800), years(age), font=render.font(72, True), fill=render.TEXT, anchor="mm")
    if gift:
        render.title_ribbon(img, CENTRE, 945 if title else 900, f"+ {gift} pièces", GOLD, 40)
    return render.to_png(img)

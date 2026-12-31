"""Top-5 podium image: places 1 to 3 on steps, 4 and 5 as rows below."""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageDraw

from bot import render
from bot.cogs.shop.catalog import FrameStyle

WIDTH, HEIGHT = 1080, 1080
EMPTY = "Personne pour l'instant"
MUTED = (200, 196, 214)
MEDALS = {1: (232, 185, 49), 2: (192, 198, 210), 3: (205, 127, 50)}
# (centre x, avatar size, step top) for places 2, 1, 3 from left to right.
_STEPS = {1: (540, 200, 560), 2: (250, 160, 620), 3: (830, 160, 660)}
STEP_TEXT = 250  # a step is 280 px wide: its texts keep 15 px clear on each side


@dataclass(frozen=True)
class PodiumEntry:
    name: str
    color: render.RGB
    value: str
    avatar: bytes | None
    frame: FrameStyle | None = None  # a bought frame replaces the medal ring
    title: str | None = None


EFFECT_SCALE = 0.7  # an edition effect reaches far past the ring: a smaller avatar keeps the name clear


def _placed(entry: PodiumEntry, size: int, top: int, medal: render.RGB) -> tuple[Image.Image, int]:
    """The framed avatar and its top edge. Rings sit 70 px above the step; an edition effect is drawn
    around a smaller avatar centred where a medal's would be."""
    if entry.frame is None or not entry.frame.effect:
        if entry.frame is None:
            disc = render.avatar_disc(entry.avatar, size, entry.name, frame=medal)
        else:
            disc = render.styled_frame(render.avatar_disc(entry.avatar, size, entry.name), entry.frame.colors,
                                       entry.frame.glow)  # fmt: skip
        return disc, top - 70 - disc.height
    medal_height = render.avatar_disc(None, size, "?", frame=medal).height
    centre = top - 70 - medal_height // 2
    disc = render.styled_frame(
        render.avatar_disc(entry.avatar, int(size * EFFECT_SCALE), entry.name),
        entry.frame.colors,
        entry.frame.glow,
        entry.frame.effect,
    )
    return disc, centre - disc.height // 2


def slots(entries: list[PodiumEntry]) -> list[tuple[PodiumEntry, int]]:
    """The podium places present, left to right (2nd, 1st, 3rd), with their place number."""
    order = [2, 1, 3]
    return [(entries[p - 1], p) for p in order if p <= len(entries)]


def render_podium(kicker: str, title: str, entries: list[PodiumEntry], footer: str) -> bytes:
    img = render.gradient((28, 22, 48), (12, 12, 18), (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(img)
    draw.text((WIDTH // 2, 70), kicker.upper(), font=render.font(30, True), fill=MUTED, anchor="mm")
    draw.text((WIDTH // 2, 130), title, font=render.font(60, True), fill=render.TEXT, anchor="mm")
    entries = entries[:5]
    if not entries:
        draw.text((WIDTH // 2, HEIGHT // 2), EMPTY, font=render.font(44, True), fill=MUTED, anchor="mm")
    for entry, place in slots(entries):
        cx, size, top = _STEPS[place]
        medal = MEDALS[place]
        render.rounded(img, (cx - 140, top, cx + 140, 800), (255, 255, 255, 22), 24)
        disc, y = _placed(entry, size, top, medal)
        img.alpha_composite(disc, (cx - disc.width // 2, y))
        name, f = render.fit_text(draw, render.clean_text(entry.name) or "?", STEP_TEXT, 34)
        draw.text((cx, top - 45), name, font=f, fill=entry.color, anchor="mm")
        if entry.title:
            title, f = render.fit_text(draw, render.clean_text(entry.title), STEP_TEXT, 22, min_size=14)
            draw.text((cx, top - 12), title, font=f, fill=MUTED, anchor="mm")
        draw.text((cx, top + 50), str(place), font=render.font(72, True), fill=medal, anchor="mm")
        value, f = render.fit_text(draw, entry.value, STEP_TEXT, 30)
        draw.text((cx, top + 120), value, font=f, fill=render.TEXT, anchor="mm")
    for i, entry in enumerate(entries[3:5]):
        y = 830 + i * 80
        render.rounded(img, (110, y, WIDTH - 110, y + 64), (255, 255, 255, 16), 20)
        draw.text((150, y + 32), str(i + 4), font=render.font(32, True), fill=MUTED, anchor="lm")
        value, vf = render.fit_text(draw, entry.value, 300, 30, bold=False)
        room = WIDTH - 150 - int(draw.textlength(value, font=vf)) - 40 - 210
        label = render.clean_text(entry.name) or "?"
        if entry.title:
            label = f"{label} · {render.clean_text(entry.title)}"
        label, nf = render.fit_text(draw, label, room, 32, min_size=20)
        draw.text((210, y + 32), label, font=nf, fill=entry.color, anchor="lm")
        draw.text((WIDTH - 150, y + 32), value, font=vf, fill=render.TEXT, anchor="rm")
    if footer:
        draw.text((WIDTH // 2, HEIGHT - 30), footer, font=render.font(24), fill=(120, 116, 140), anchor="mm")
    return render.to_png(img)

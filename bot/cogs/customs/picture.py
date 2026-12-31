"""The teams of a custom as a landscape picture: both sides face to face, one row per lane.

Pure Pillow. Texts are large on purpose: Discord shows the picture about 400 px wide on a phone.
"""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageDraw

from bot import render
from bot.render import RGB
from bot.render.member import Look, framed_avatar, name_fill, pill

FILENAME = "equipes.png"
WIDTH, HEIGHT = 1600, 900
HALF = WIDTH // 2
HEADER, ROW = 140, 144
AVATAR_BOX, AVATAR_X = 116, 70
MIN_DETAILS = 22  # smaller is unreadable on a phone: the title is cut instead
TEXT_X, TEXT_WIDTH = 210, 530  # from the side's edge; stops 60 px before the middle
LANES = ("TOP", "JGL", "MID", "ADC", "SUP")
BASE: RGB = (22, 23, 30)
BLUE: RGB = (90, 155, 255)
RED: RGB = (245, 95, 105)
MUTED: RGB = (196, 198, 210)
PLAIN_TITLE: RGB = (130, 130, 150)


@dataclass(frozen=True)
class Player:
    look: Look
    rank: str | None
    guest: bool


def _details(img: Image.Image, x: int, y: int, title: str, rank: str, accent: RGB, right: bool) -> None:
    """The title pill then the rank, away from the side's edge, both shrinking until they fit."""
    draw = ImageDraw.Draw(img)
    size, gap = 28, 14

    def widths(size: int) -> tuple[float, float]:
        pill_width = draw.textlength(title, font=render.font(size, True)) + size * 1.4 + gap if title else 0
        return pill_width, draw.textlength(rank, font=render.font(size))

    while sum(widths(size)) > TEXT_WIDTH and size > MIN_DETAILS:
        size -= 2
    if title:
        room = int(TEXT_WIDTH - widths(size)[1] - size * 1.4 - gap)
        title, _ = render.fit_text(draw, title, max(room, 40), size, min_size=size)
        used = pill(img, x, y, title, accent, size, "right" if right else "left") + gap
        x += -used if right else used
    if rank:
        middle = y + round(size * 1.8) // 2
        draw = ImageDraw.Draw(img)
        draw.text((x, middle), rank, font=render.font(size), fill=MUTED, anchor="rm" if right else "lm")


def _player(img: Image.Image, player: Player, middle: int, right: bool) -> None:
    look = player.look
    avatar = framed_avatar(look, AVATAR_BOX)
    img.alpha_composite(avatar, (WIDTH - AVATAR_X - AVATAR_BOX if right else AVATAR_X, middle - AVATAR_BOX // 2))
    x = WIDTH - TEXT_X if right else TEXT_X
    title, rank = render.clean_text(look.title or ""), render.clean_text(player.rank or "")
    draw = ImageDraw.Draw(img)
    name, font = render.fit_text(draw, render.clean_text(look.name) or "?", TEXT_WIDTH, 48, min_size=30)
    fill = MUTED if player.guest else name_fill(look)
    side = "r" if right else "l"
    if not title and not rank:
        draw.text((x, middle), name, font=font, fill=fill, anchor=side + "m")
        return
    draw.text((x, middle - 6), name, font=font, fill=fill, anchor=side + "s")
    _details(img, x, middle + 10, title, rank, look.name_color or PLAIN_TITLE, right)


def render_teams(
    number: int,
    blue: list[Player],
    red: list[Player],
    p_blue: float,
    score: tuple[int, int] | None,
    winner: str | None,
) -> bytes:
    """`blue` and `red` in lane order. Once there is a `winner`, the other side goes dark.
    `score` is the series', once these two teams have met before."""
    img = Image.new("RGBA", (WIDTH, HEIGHT), (*BASE, 255))
    for x, colour in ((0, BLUE), (HALF, RED)):
        tint: RGB = (colour[0] // 4, colour[1] // 4, colour[2] // 4)
        img.paste(render.gradient(tint, BASE, (HALF, HEIGHT)), (x, 0))

    for i in range(len(LANES)):
        top = HEADER + i * ROW
        middle = top + ROW // 2
        render.rounded(img, (40, top, WIDTH - 40, top + 1), (255, 255, 255, 40), 0)
        for team, right in ((blue, False), (red, True)):
            if i < len(team):
                _player(img, team[i], middle, right)

    if winner in ("blue", "red"):
        x = HALF if winner == "blue" else 0
        render.rounded(img, (x, 0, x + HALF - 1, HEIGHT), (8, 8, 12, 135), 0)

    # Lanes and header come last: they belong to both sides and stay readable over the veil.
    for i, lane in enumerate(LANES):
        middle = HEADER + i * ROW + ROW // 2
        render.rounded(img, (HALF - 48, middle - 24, HALF + 48, middle + 24), (0, 0, 0, 110), 24)
        ImageDraw.Draw(img).text((HALF, middle), lane, font=render.font(28, True), fill=MUTED, anchor="mm")
    draw = ImageDraw.Draw(img)
    blue_pct = round(p_blue * 100)
    middle = 44 if score else 70
    draw.text((HALF, middle), f"CUSTOM · PARTIE {number}", font=render.font(34, True), fill=render.TEXT, anchor="mm")
    if score:
        draw.text((HALF, 96), f"Série  {score[0]} – {score[1]}", font=render.font(32), fill=MUTED, anchor="mm")
    sides = (
        ("blue", f"BLEU  {blue_pct} %", BLUE, 60, "l"),
        ("red", f"{100 - blue_pct} %  ROUGE", RED, WIDTH - 60, "r"),
    )
    for side, label, colour, x, anchor in sides:
        won = side == winner
        draw.text((x, 44 if won else 70), label, font=render.font(48, True), fill=colour, anchor=anchor + "m")
        if won:
            pill(img, x, 78, "VICTOIRE", colour, 28, "right" if anchor == "r" else "left")
    return render.to_png(img)

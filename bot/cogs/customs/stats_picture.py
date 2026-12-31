"""The customs ranking and a player's card as pictures. Pure Pillow; members are drawn as everywhere else.

Texts are large on purpose: Discord shows these about 400 px wide on a phone.
"""

from __future__ import annotations

from collections.abc import Mapping

from PIL import Image, ImageDraw

from bot import render
from bot.cogs.customs.picture import BASE, LANES, MUTED, PLAIN_TITLE
from bot.cogs.customs.stats import SORTS, PlayerStats, Row, number
from bot.render import RGB
from bot.render.member import Look, framed_avatar, name_fill, pill

RANKING_FILE, PLAYER_FILE = "classement-customs.png", "stats-customs.png"
WIDTH, MARGIN = 1080, 40
TOP_TINT: RGB = (34, 38, 62)
GOLD: RGB = (240, 200, 90)
WIN: RGB = (95, 200, 140)
LOSS: RGB = (225, 100, 105)
MEDALS: tuple[RGB, ...] = (GOLD, (200, 206, 218), (205, 140, 90))

HEADER, ROW = 190, 116
NAME_X, NAME_WIDTH = 206, 280
# Column → right edge of its numbers.
COLUMNS = (
    ("games", "V – D", 618),
    ("win", "% V", 750),
    ("kda", "KDA", 855),
    ("mvp", "MVP", 940),
    ("note", "Note", 1035),
)


def _canvas(height: int) -> Image.Image:
    img = Image.new("RGBA", (WIDTH, height), (*BASE, 255))
    img.paste(render.gradient(TOP_TINT, BASE, (WIDTH, height)), (0, 0))
    return img


def _cells(row: Row) -> dict[str, str]:
    return {
        "games": f"{row.wins} – {row.games - row.wins}",
        "win": f"{row.rate * 100:.0f} %",
        "kda": number(row.kda),
        "mvp": str(row.mvp) if row.kda is not None else "—",
        "note": number(row.note),
    }


def render_ranking(rows: list[tuple[int, Row]], looks: Mapping[int, Look], sort: str, asker: int | None) -> bytes:
    """`looks` by person id; a player without one is drawn plain."""
    gap = 26 if len(rows) > 1 and rows[-1][0] > rows[-2][0] + 1 else 0  # the asker's row, set apart
    img = _canvas(HEADER + ROW * len(rows) + gap + 24)
    draw = ImageDraw.Draw(img)
    draw.text((MARGIN, 62), "Classement des customs", font=render.font(50, True), fill=render.TEXT, anchor="lm")
    for key, label, right in COLUMNS:
        chosen = key == sort
        draw.text((right, 150), label, font=render.font(28, chosen), fill=GOLD if chosen else MUTED, anchor="rm")
    draw.text((MARGIN, 150), f"Tri : {SORTS[sort].lower()}", font=render.font(28), fill=MUTED, anchor="lm")

    for i, (rank, row) in enumerate(rows):
        top = HEADER + i * ROW + (gap if i == len(rows) - 1 else 0)
        middle = top + ROW // 2
        shade = 46 if row.person_id == asker else 14 if i % 2 == 0 else 0
        if shade:
            render.rounded(img, (20, top + 3, WIDTH - 20, top + ROW - 3), (255, 255, 255, shade), 20)
        look = looks.get(row.person_id) or Look(row.name)
        img.alpha_composite(framed_avatar(look, 92), (100, middle - 46))
        draw = ImageDraw.Draw(img)
        colour = MEDALS[rank - 1] if rank <= 3 else MUTED
        draw.text((62, middle), str(rank), font=render.font(38, True), fill=colour, anchor="mm")
        name, font = render.fit_text(draw, render.clean_text(look.name) or "?", NAME_WIDTH, 38, min_size=28)
        title = render.clean_text(look.title or "")
        if title:
            draw.text((NAME_X, middle - 4), name, font=font, fill=name_fill(look), anchor="ls")
            title, _ = render.fit_text(draw, title, NAME_WIDTH - 32, 22, min_size=22)
            pill(img, NAME_X, middle + 8, title, look.name_color or PLAIN_TITLE, 22)
            draw = ImageDraw.Draw(img)
        else:
            draw.text((NAME_X, middle), name, font=font, fill=name_fill(look), anchor="lm")
        for (key, _, right), text in zip(COLUMNS, _cells(row).values(), strict=True):
            chosen = key == sort
            fill = GOLD if chosen else render.TEXT
            draw.text((right, middle), text, font=render.font(32, chosen), fill=fill, anchor="rm")
    return render.to_png(img)


def _tile(img: Image.Image, x: int, width: int, value: str, label: str) -> None:
    render.rounded(img, (x, 250, x + width, 390), (255, 255, 255, 18), 22)
    draw = ImageDraw.Draw(img)
    draw.text((x + width // 2, 304), value, font=render.font(50, True), fill=render.TEXT, anchor="mm")
    draw.text((x + width // 2, 358), label, font=render.font(26), fill=MUTED, anchor="mm")


def _line(img: Image.Image, x: int, y: int, width: int, left: str, small: str, games: int, wins: int) -> None:
    """A lane or a champion: name (and level), then the wins and defeats on the right."""
    draw = ImageDraw.Draw(img)
    score = f"{wins} – {games - wins}"
    room = width - int(draw.textlength(score, font=render.font(30, True))) - 24
    draw.text((x + width, y), score, font=render.font(30, True), fill=render.TEXT, anchor="rm")
    if small:
        draw.text((x, y), left, font=render.font(30, True), fill=MUTED, anchor="lm")
        x, room = x + 84, room - 84
        left = small
    text, font = render.fit_text(draw, render.clean_text(left), room, 30, min_size=24)
    draw.text((x, y), text, font=font, fill=render.TEXT, anchor="lm")


def render_player(look: Look, rank: str | None, p: PlayerStats) -> bytes:
    lines = max(len(p.lanes), len(p.champions), 1)
    recent_y = 480 + lines * 56 + 30
    height = recent_y + (150 if p.recent else 0)
    img = _canvas(height)
    img.alpha_composite(framed_avatar(look, 170), (MARGIN, 40))
    draw = ImageDraw.Draw(img)
    name, font = render.fit_text(draw, render.clean_text(look.name) or "?", 780, 60, min_size=34)
    draw.text((244, 108), name, font=font, fill=name_fill(look), anchor="ls")
    x, title = 244, render.clean_text(look.title or "")
    if title:
        title, _ = render.fit_text(draw, title, 440, 28, min_size=28)
        x += pill(img, x, 134, title, look.name_color or PLAIN_TITLE, 28) + 18
    if rank:
        ImageDraw.Draw(img).text((x, 159), render.clean_text(rank), font=render.font(32), fill=MUTED, anchor="lm")

    tiles = (
        (f"{p.wins / p.games * 100:.0f} %" if p.games else "—", f"{p.wins} V – {p.games - p.wins} D"),
        (number(p.note), "Note sur 10"),
        (number(p.kda, 2), "KDA"),
        (str(p.mvp) if p.kda is not None else "—", f"MVP · {p.ace} ACE"),
    )
    width = (WIDTH - 2 * MARGIN - 3 * 20) // 4
    for i, (value, label) in enumerate(tiles):
        _tile(img, MARGIN + i * (width + 20), width, value, label)

    half = (WIDTH - 2 * MARGIN - 60) // 2
    right = MARGIN + half + 60
    draw = ImageDraw.Draw(img)
    draw.text((MARGIN, 440), "Postes", font=render.font(34, True), fill=GOLD, anchor="lm")
    if p.champions:
        draw.text((right, 440), "Champions", font=render.font(34, True), fill=GOLD, anchor="lm")
    for i, lane in enumerate(p.lanes):
        _line(img, MARGIN, 500 + i * 56, half, LANES[lane.lane], lane.label, lane.games, lane.wins)
    for i, (champion, games, wins) in enumerate(p.champions):
        _line(img, right, 500 + i * 56, half, champion, "", games, wins)

    if p.recent:
        draw = ImageDraw.Draw(img)
        label = "Dernière partie" if len(p.recent) == 1 else f"{len(p.recent)} dernières parties"
        draw.text((MARGIN, recent_y + 10), label, font=render.font(34, True), fill=GOLD, anchor="lm")
        hint = "résultat et note, la plus récente à droite"
        draw.text((WIDTH - MARGIN, recent_y + 10), hint, font=render.font(26), fill=MUTED, anchor="rm")
        box, space = 88, 13
        for i, (won, note) in enumerate(reversed(p.recent)):
            x = MARGIN + i * (box + space)
            colour = WIN if won else LOSS
            render.rounded(img, (x, recent_y + 44, x + box, recent_y + 114), (*colour, 90), 16)
            text = "V" if won else "D"
            middle = (x + box // 2, recent_y + 79)
            if note is not None:
                text += f" {number(note, 0)}"
            ImageDraw.Draw(img).text(middle, text, font=render.font(32, True), fill=render.TEXT, anchor="mm")
    return render.to_png(img)

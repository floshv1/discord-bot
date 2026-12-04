"""The level-up card: a 1080×540 banner, short enough not to flood the chat."""

from __future__ import annotations

from PIL import ImageDraw

from bot import render

WIDTH, HEIGHT = 1080, 540
MUTED = (220, 214, 232)
GOLD = (232, 185, 49)


def render_level_card(
    name: str,
    color: render.RGB,
    level: int,
    role_name: str | None,
    coins: int,
    avatar: bytes | None,
) -> bytes:
    img = render.gradient((20, 20, 24), (120, 40, 160), (WIDTH, HEIGHT))
    disc = render.avatar_disc(avatar, 240, name, frame=GOLD)
    img.alpha_composite(disc, (230 - disc.width // 2, HEIGHT // 2 - disc.height // 2))
    draw = ImageDraw.Draw(img)
    draw.text((440, 110), "NIVEAU GLOBAL", font=render.font(30, True), fill=MUTED)
    draw.text((432, 140), str(level), font=render.font(190, True), fill=render.TEXT)
    draw.text((440, 365), render.clean_text(name)[:28] or "?", font=render.font(44, True), fill=color)
    if role_name:
        draw.text((440, 422), f"Nouveau rôle : {render.clean_text(role_name)}", font=render.font(30), fill=MUTED)
    if coins > 0:
        label = f"+ {coins} pièces"
        w = int(draw.textlength(label, font=render.font(28, True))) + 60
        render.rounded(img, (WIDTH - 60 - w, 60, WIDTH - 60, 120), (0, 0, 0, 110), 30)
        draw.text((WIDTH - 60 - w // 2, 90), label, font=render.font(28, True), fill=GOLD, anchor="mm")
    return render.to_png(img)

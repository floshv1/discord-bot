"""The shop window: one picture of the whole catalogue in the shop channel, with two buttons.

Before the season opens it only says when the shop opens (the buttons answer "closed"). The
picture is built from the catalogue, so a new item or price shows at the next refresh.
"""

from __future__ import annotations

import datetime as dt

import discord
from PIL import Image, ImageDraw

from bot import render
from bot.cogs.levels.schedule import paris_label
from bot.cogs.shop import catalog
from bot.cogs.shop.catalog import Category, Edition
from bot.core.discord_utils import publish
from bot.render import editions

__all__ = ["publish"]

WIDTH, HEIGHT = 1080, 1480  # the height is a first guess, see render_showcase
GAP = 44  # between two sections
MARGIN = 70
MUTED = (200, 196, 214)
GOLD = (232, 185, 49)
PANEL = (255, 255, 255, 14)
OPEN_ID = "shop:showcase:open"
EDIT_ID = "shop:showcase:edit"
FILENAME = "boutique.png"
OPEN_TEXT = (
    "Couleurs de pseudo, titres, cadres et fonds de profil : tout s'achète avec les pièces gagnées "
    "en jouant. Essaie avant d'acheter dans la **cabine d'essayage**."
)


def closed_text(when: dt.datetime | None) -> str:
    opening = f"le **{paris_label(when)}**" if when else "au lancement de la saison"
    return (
        f"La boutique ouvre {opening}. Couleurs de pseudo, titres, cadres et fonds de profil, "
        "à acheter avec les pièces gagnées en jouant."
    )


def _coins(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _prices(category: Category) -> str:
    prices = sorted(
        {item.price for item in catalog.in_category(category) if item.edition is None and not item.on_request}
    )
    return " / ".join(_coins(p) for p in prices) + " pièces"


def _header(draw: ImageDraw.ImageDraw, y: int, name: str, price: str) -> int:
    draw.text((MARGIN, y), name, font=render.font(34, True), fill=render.TEXT, anchor="lm")
    draw.text((WIDTH - MARGIN, y), price, font=render.font(26, True), fill=GOLD, anchor="rm")
    return y + 40


def _columns(count: int) -> list[int]:
    step = (WIDTH - 2 * MARGIN) / count
    return [round(MARGIN + step * (i + 0.5)) for i in range(count)]


def render_showcase(edition: Edition | None = None) -> bytes:
    """The catalogue; an open limited edition gets a banner on top. The picture is as tall as its content:
    the titles take more or fewer rows with the font."""
    height = _draw(HEIGHT)[1]
    img = _draw(height)[0]
    if edition is not None:
        img = _with_banner(img, edition)
    return render.to_png(img)


def _draw(height: int) -> tuple[Image.Image, int]:
    """The catalogue on a picture of `height` px, and the height it needs."""
    img = render.gradient((28, 22, 48), (12, 12, 18), (WIDTH, height))
    draw = ImageDraw.Draw(img)
    draw.text((WIDTH // 2, 60), "LA BOUTIQUE", font=render.font(30, True), fill=MUTED, anchor="mm")
    draw.text((WIDTH // 2, 115), "Habille ton profil", font=render.font(56, True), fill=render.TEXT, anchor="mm")

    # Name colours: 8 base + 4 premium, two rows of six swatches.
    y = _header(draw, 200, "Couleurs de pseudo", _prices("couleur"))
    colours = [(name, rgb, False) for name, rgb in catalog.COLORS.values()]
    colours += [(name, rgb, True) for name, rgb in catalog.PREMIUM_COLORS.values()]
    for i, (name, rgb, premium) in enumerate(colours):
        cx, cy = _columns(6)[i % 6], y + 40 + (i // 6) * 105
        if premium:
            draw.ellipse((cx - 33, cy - 33, cx + 33, cy + 33), outline=GOLD, width=3)
        draw.ellipse((cx - 27, cy - 27, cx + 27, cy + 27), fill=rgb)
        label, f = render.fit_text(draw, name, 150, 20, min_size=14)
        draw.text((cx, cy + 50), label, font=f, fill=rgb, anchor="mm")

    y += 40 + 105 + 62 + GAP

    # Frames: one ring each.
    y = _header(draw, y, "Cadres", _prices("cadre"))
    frames = catalog.regular(catalog.FRAMES)
    for cx, frame in zip(_columns(len(frames)), frames.values(), strict=True):
        disc = render.styled_frame(render.avatar_disc(None, 96, frame.name), frame.colors, frame.glow)
        img.alpha_composite(disc, (cx - disc.width // 2, y + 70 - disc.height // 2))
        draw.text((cx, y + 140), frame.name, font=render.font(22, True), fill=MUTED, anchor="mm")

    y += 156 + GAP

    # Backgrounds: gradient tiles, four per row.
    y = _header(draw, y, "Fonds de profil", _prices("fond"))
    tile_w, tile_h = 220, 86
    for i, (name, top, bottom) in enumerate(catalog.regular(catalog.BACKGROUNDS).values()):
        cx, ty = _columns(4)[i % 4], y + 10 + (i // 4) * (tile_h + 16)
        tile = render.gradient(top, bottom, (tile_w, tile_h))
        mask = Image.new("L", (tile_w, tile_h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, tile_w - 1, tile_h - 1), radius=18, fill=255)
        img.paste(tile, (cx - tile_w // 2, ty), mask)
        label, f = render.fit_text(draw, name, tile_w - 20, 24)
        draw.text((cx, ty + tile_h // 2), label, font=f, fill=render.TEXT, anchor="mm")

    y += 10 + 2 * (tile_h + 16) + GAP

    # Titles: wrapped pills.
    y = _header(draw, y, "Titres", _prices("titre"))
    x, row_y = MARGIN, y + 10
    for text in catalog.regular(catalog.TITLES).values():
        width = int(draw.textlength(render.clean_text(text), font=render.font(22, True))) + 48
        if x + width > WIDTH - MARGIN:
            x, row_y = MARGIN, row_y + 60
        x = render.chip(img, x, row_y, text, render.TEXT, PANEL, size=22)

    # Everything else, two short lines.
    y = _header(draw, row_y + 60 + GAP, "Et aussi", "")
    price = {k: _coins(catalog.BY_KEY[k].price) for k in ("accent", "badge_slot:4", "badge_slot:5", "streak_freeze")}
    lines = (
        f"Couleur d'accent {price['accent']} · Gel de série LoLdle {price['streak_freeze']}",
        f"Emplacements de badge : 4e {price['badge_slot:4']} · 5e {price['badge_slot:5']}",
    )
    for i, line in enumerate(lines):
        text, f = render.fit_text(draw, line, WIDTH - 2 * MARGIN, 26, bold=False)
        draw.text((MARGIN, y + 10 + i * 40), text, font=f, fill=MUTED, anchor="lm")
    footer = "/boutique ou les boutons ci-dessous"
    draw.text((WIDTH // 2, height - 40), footer, font=render.font(24), fill=MUTED, anchor="mm")
    return img, y + 10 + 40 * len(lines) + 70


BANNER = 330


def _with_banner(catalogue: Image.Image, edition: Edition) -> Image.Image:
    """The open edition above the catalogue: its name, end date, and its three pieces."""
    out = render.gradient((60, 40, 20), (28, 22, 48), (WIDTH, BANNER + catalogue.height))
    out.alpha_composite(catalogue, (0, BANNER))
    draw = ImageDraw.Draw(out)
    draw.text(
        (WIDTH // 2, 50), f"ÉDITION LIMITÉE · JUSQU'AU {edition.end:%d/%m}", font=render.font(28, True),
        fill=GOLD, anchor="mm",
    )  # fmt: skip
    name, f = render.fit_text(draw, edition.name, WIDTH - 2 * MARGIN, 46)
    draw.text((WIDTH // 2, 105), name, font=f, fill=render.TEXT, anchor="mm")
    frame = catalog.FRAMES[edition.key]
    top, bottom = catalog.BACKGROUNDS[edition.key][1:]
    cx = _columns(3)
    size = 80 if frame.effect else 110  # an effect reaches past the ring: keep it inside the banner
    disc = render.styled_frame(
        render.avatar_disc(None, size, frame.name), frame.colors, frame.glow, effect=frame.effect
    )
    out.alpha_composite(disc, (cx[0] - disc.width // 2, 215 - disc.height // 2))
    scene_key = catalog.SCENES.get(edition.key)
    drawn = editions.scene(scene_key, (230, 110)) if scene_key else None
    tile = drawn.convert("RGBA") if drawn is not None else render.gradient(top, bottom, (230, 110))
    mask = Image.new("L", tile.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, tile.width - 1, tile.height - 1), radius=18, fill=255)
    out.paste(tile, (cx[1] - tile.width // 2, 160), mask)
    title, f = render.fit_text(draw, catalog.TITLES[edition.key], 280, 30)
    width = int(draw.textlength(title, font=f)) + 48
    render.rounded(out, (cx[2] - width // 2, 190, cx[2] + width // 2, 250), PANEL, 30)
    draw.text((cx[2], 220), title, font=f, fill=render.TEXT, anchor="mm")
    prices = catalog.EDITION_PRICES
    labels = (
        f"Cadre {_coins(prices['frame'])}",
        f"Fond {_coins(prices['bg'])}",
        f"Titre {_coins(prices['title'])}",
    )
    for x, label in zip(cx, labels, strict=True):
        draw.text((x, 300), label, font=render.font(24, True), fill=GOLD, anchor="mm")
    return out


def window_embed(launched: bool, when: dt.datetime | None) -> discord.Embed:
    embed = discord.Embed(
        title="🛍️ La boutique", description=OPEN_TEXT if launched else closed_text(when), color=discord.Color.gold()
    )
    if launched:
        embed.set_image(url=f"attachment://{FILENAME}")
    return embed


def _shop_cog(interaction: discord.Interaction):
    return interaction.client.cogs.get("ShopCog")  # type: ignore[attr-defined]


class ShowcaseView(discord.ui.View):
    """Persistent: the same buttons answer after a restart."""

    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(label="Ouvrir la boutique", emoji="🛍️", style=discord.ButtonStyle.success, custom_id=OPEN_ID)
    async def open_shop(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        cog = _shop_cog(interaction)
        if cog is not None:
            await cog.shop.callback(cog, interaction)

    @discord.ui.button(label="Modifier mon profil", emoji="🎨", style=discord.ButtonStyle.secondary, custom_id=EDIT_ID)
    async def edit_profile(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        cog = _shop_cog(interaction)
        if cog is not None:
            await cog.edit_profile.callback(cog, interaction)

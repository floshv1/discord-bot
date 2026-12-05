"""A bought title and frame show wherever a member appears: podium, text board, level card, LoLdle."""

import datetime as dt
import io
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image, ImageDraw

from bot import render
from bot.cogs.rankings import podium
from bot.cogs.rankings.podium import PodiumEntry
from bot.cogs.shop import catalog
from bot.cogs.shop import service as shop_service

# --- text that must stay inside its box ------------------------------------------------------


def test_fit_text_shrinks_then_cuts():
    draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    text, f = render.fit_text(draw, "niv. 12 · 12,345 XP", 250, 30)
    assert draw.textlength(text, font=f) <= 250
    text, f = render.fit_text(draw, "x" * 200, 250, 30)
    assert draw.textlength(text, font=f) <= 250 and text.endswith("…")
    assert render.fit_text(draw, "court", 250, 30)[0] == "court"


def _first_place(value: str) -> Image.Image:
    entry = PodiumEntry("Flo", (247, 245, 240), value, None)
    return Image.open(io.BytesIO(podium.render_podium("SAISON 1", "Niveaux", [entry], "")))


def test_podium_value_stays_on_its_step():
    # The first step spans x 400..680; its value row sits at y = 560 + 120.
    short, long = _first_place("1 XP"), _first_place("niv. 120 · 1,234,567 XP")
    for x in (380, 395, 685, 700):
        for y in range(660, 700):
            assert short.getpixel((x, y)) == long.getpixel((x, y)), (x, y)


# --- the looks of many members in one query ------------------------------------------------------


@pytest.mark.asyncio
async def test_looks_resolves_title_and_frame_per_member():
    pool = MagicMock()
    pool.fetch = AsyncMock(
        return_value=[
            {
                "user_id": 7,
                "background": None,
                "frame": "frame:neon",
                "title": "title:stratege",
                "color": None,
                "accent": None,
                "badges": [],
            },  # fmt: skip
        ]
    )
    with patch.object(shop_service, "get_pool", return_value=pool):
        looks = await shop_service.looks(1, [7, 8])
    assert looks[7].title == catalog.TITLES["stratege"]
    assert looks[7].frame == catalog.FRAMES["neon"]
    assert 8 not in looks
    with patch.object(shop_service, "get_pool", return_value=pool):
        assert await shop_service.looks(1, []) == {}


# --- #classements ------------------------------------------------------------------------------


def _guild():
    member = MagicMock(display_name="Flo")
    member.display_avatar.with_size.return_value.read = AsyncMock(return_value=None)
    guild = MagicMock()
    guild.id = 1
    guild.get_member.return_value = member
    return guild


@pytest.mark.asyncio
async def test_podium_entries_wear_the_bought_title_and_frame():
    from bot.cogs.rankings import cog as rankings_cog
    from bot.cogs.shop.style import Resolved

    c = rankings_cog.RankingsCog(MagicMock())
    look = Resolved(title="Stratège", frame=catalog.FRAMES["neon"])
    with (
        patch.object(rankings_cog.shop_service, "looks", AsyncMock(return_value={7: look})),
        patch.object(rankings_cog.LevelsCog, "_avatar", AsyncMock(return_value=None)),
    ):
        entries = await c._entries(_guild(), [(7, "1 XP")])
    assert entries[0].title == "Stratège" and entries[0].frame == catalog.FRAMES["neon"]


def test_text_board_shows_titles():
    from bot.cogs.rankings import cog as rankings_cog

    c = rankings_cog.RankingsCog(MagicMock())
    embed = c._text_embed(_guild(), [{"user_id": 7, "xp": 100}], [], titles={7: "Stratège"})
    assert "Flo · Stratège" in embed.fields[0].value


# --- level card -----------------------------------------------------------------------------------


def test_level_card_renders_frame_and_title():
    from bot.cogs.levels import cards

    png = cards.render_level_card(
        "Flo", (247, 245, 240), 12, "Niveau 10", 300, None, frame=catalog.FRAMES["neon"], title="Stratège"
    )
    assert png[:4] == b"\x89PNG"


@pytest.mark.asyncio
async def test_level_up_card_gets_the_member_look():
    from bot.cogs.levels import cog as levels_cog
    from bot.cogs.levels.service import XpChange
    from bot.cogs.shop.style import Resolved

    bot = MagicMock()
    bot.config.guild_id = 1
    c = levels_cog.LevelsCog(bot)
    c._config = {"announce_channel_id": 5}
    channel = MagicMock()
    channel.send = AsyncMock()
    guild = _guild()
    guild.get_channel.return_value = channel
    member = MagicMock(id=7, display_name="Flo")
    change = MagicMock(spec=XpChange, new_global=12)
    with (
        patch.object(levels_cog.shop_service, "looks", AsyncMock(return_value={7: Resolved(title="Stratège")})),
        patch.object(levels_cog.cards, "render_level_card", return_value=b"png") as render_card,
        patch.object(levels_cog.LevelsCog, "_avatar", AsyncMock(return_value=None)),
    ):
        await c._announce(guild, member, change, None, True, 0)
    assert render_card.call_args.kwargs["title"] == "Stratège"


# --- LoLdle ------------------------------------------------------------------------------------------


def test_loldle_images_carry_titles():
    from bot.cogs.loldle import images

    plain = images.PlayerCard("Flo", None, [["green"] * 9], 1, True, True)
    titled = images.PlayerCard("Flo", None, [["green"] * 9], 1, True, True, title="Stratège")
    assert images.render_game(titled)[:4] == b"\x89PNG"
    assert images._block_height([titled]) > images._block_height([plain])
    assert images.render_recap(dt.date(2027, 1, 2), 0, [titled, plain])[:4] == b"\x89PNG"


@pytest.mark.asyncio
async def test_recap_cards_carry_titles():
    from bot.cogs.loldle import cog as loldle_cog
    from bot.cogs.shop.style import Resolved

    c = loldle_cog.LoldleCog(MagicMock())
    c._player_face = AsyncMock(return_value=("Flo", None))
    results = [{"user_id": 7, "tries": 2, "score": 0}]
    with (
        patch.object(loldle_cog.service, "day_grids", AsyncMock(return_value={})),
        patch.object(loldle_cog.shop_service, "looks", AsyncMock(return_value={7: Resolved(title="Stratège")})),
    ):
        cards = await c._recap_cards(1, dt.date(2027, 1, 2), results, [])
    assert cards[0].title == "Stratège"

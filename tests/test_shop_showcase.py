"""The shop window: a picture of the catalogue in the shop channel, with buttons to open the shop.
Before the season, it only says when the shop opens."""

import datetime as dt
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image

from bot.cogs.shop import showcase

JAN_1 = dt.datetime(2026, 12, 31, 23, 0, tzinfo=dt.UTC)  # 01/01/2027 00:00 in Paris


def test_showcase_picture_renders():
    image = Image.open(io.BytesIO(showcase.render_showcase()))
    assert image.width == showcase.WIDTH


def test_closed_text_names_the_opening():
    assert "lancement" in showcase.closed_text(None)
    assert "01/01/2027 à 00:00" in showcase.closed_text(JAN_1)


def test_window_buttons_survive_a_restart():
    view = showcase.ShowcaseView()
    assert view.timeout is None
    assert {b.custom_id for b in view.children} == {showcase.OPEN_ID, showcase.EDIT_ID}


def _cog(row):
    from bot.cogs.shop import cog as shop_cog

    channel = MagicMock()
    guild = MagicMock()
    guild.get_channel.return_value = channel
    bot = MagicMock()
    bot.get_guild.return_value = guild
    pool = MagicMock()
    pool.fetchrow = AsyncMock(return_value=row)
    pool.execute = AsyncMock()
    return shop_cog, shop_cog.ShopCog(bot), pool


@pytest.mark.asyncio
async def test_no_shop_channel_publishes_nothing():
    shop_cog, c, pool = _cog(None)
    with (
        patch.object(shop_cog, "get_pool", return_value=pool),
        patch.object(shop_cog.showcase, "publish", AsyncMock()) as publish,
    ):
        await c.refresh_showcase(1)
    publish.assert_not_awaited()


@pytest.mark.asyncio
async def test_window_before_launch_only_says_when_it_opens():
    shop_cog, c, pool = _cog({"showcase_channel_id": 5, "showcase_message_id": None})
    with (
        patch.object(shop_cog, "get_pool", return_value=pool),
        patch.object(shop_cog.levels_service, "active_season", AsyncMock(return_value=None)),
        patch.object(shop_cog.schedule, "get_launch", AsyncMock(return_value=JAN_1)),
        patch.object(shop_cog.showcase, "publish", AsyncMock(return_value=99)) as publish,
    ):
        await c.refresh_showcase(1)
    kwargs = publish.await_args.kwargs
    assert kwargs["file"] is None and "01/01/2027" in kwargs["embed"].description
    assert 99 in pool.execute.await_args.args


@pytest.mark.asyncio
async def test_window_after_launch_shows_the_catalogue():
    shop_cog, c, pool = _cog({"showcase_channel_id": 5, "showcase_message_id": 98})
    with (
        patch.object(shop_cog, "get_pool", return_value=pool),
        patch.object(shop_cog.levels_service, "active_season", AsyncMock(return_value={"number": 1})),
        patch.object(shop_cog.showcase, "publish", AsyncMock(return_value=98)) as publish,
    ):
        await c.refresh_showcase(1)
    assert publish.await_args.args[1] == 98
    assert publish.await_args.kwargs["file"] is not None
    assert isinstance(publish.await_args.kwargs["view"], showcase.ShowcaseView)


@pytest.mark.asyncio
async def test_open_button_opens_the_shop_in_private():
    from bot.cogs.shop import cog as shop_cog

    c = shop_cog.ShopCog(MagicMock())
    c.shop = MagicMock()
    c.shop.callback = AsyncMock()
    i = MagicMock()
    i.client.cogs = {"ShopCog": c}
    view = showcase.ShowcaseView()
    button = next(b for b in view.children if b.custom_id == showcase.OPEN_ID)
    await button.callback(i)
    c.shop.callback.assert_awaited_once_with(c, i)


@pytest.mark.asyncio
async def test_launch_opens_the_window():
    from bot.cogs.levels import cog as levels_cog

    bot = MagicMock()
    bot.config.guild_id = 1
    shop = MagicMock()
    shop.refresh_showcase = AsyncMock()
    bot.cogs = {"ShopCog": shop}
    c = levels_cog.LevelsCog(bot)
    c.refresh = AsyncMock()
    with (
        patch.object(levels_cog, "mark_coins_dirty"),
        patch.object(levels_cog, "refresh_currency_panel", AsyncMock()),
    ):
        await c.after_launch(1)
    shop.refresh_showcase.assert_awaited_once_with(1)


@pytest.mark.asyncio
async def test_setup_boutique_with_a_channel_posts_the_window(monkeypatch):
    from bot.cogs.setup import cog as setup_cog

    monkeypatch.setattr(setup_cog.shop_roles, "ensure_color_roles", AsyncMock(return_value=({}, [])))
    monkeypatch.setattr(setup_cog.shop_roles, "set_role_ids", AsyncMock())
    monkeypatch.setattr(setup_cog.shop_requests, "custom_role_ids", AsyncMock(return_value=[]))
    pool = MagicMock()
    pool.execute = AsyncMock()
    pool.fetchrow = AsyncMock(return_value=None)
    monkeypatch.setattr(setup_cog, "get_pool", lambda: pool)
    shop = MagicMock()
    shop.refresh_showcase = AsyncMock()
    bot = MagicMock()
    bot.cogs = {"ShopCog": shop}
    interaction = MagicMock()
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.guild.id = 1
    interaction.guild_id = 1
    interaction.guild.me = SimpleNamespace(top_role=SimpleNamespace(position=5))
    interaction.guild.get_role = lambda rid: None
    salon = MagicMock(id=42, mention="#boutique")

    cog = setup_cog.SetupCog(bot)
    await cog.setup_shop.callback(cog, interaction, salon)

    assert 42 in pool.execute.await_args.args
    shop.refresh_showcase.assert_awaited_once_with(1)
    assert "#boutique" in interaction.followup.send.await_args.args[0]


# --- lot 3a: limited editions on the window -------------------------------------------------------


def test_window_with_an_edition_has_a_banner():
    from bot.cogs.shop import catalog

    plain = Image.open(io.BytesIO(showcase.render_showcase()))
    banner = Image.open(io.BytesIO(showcase.render_showcase(catalog.EDITIONS["lol2027"])))
    assert banner.width == showcase.WIDTH and banner.height > plain.height


def _hourly_cog(inserted):
    from bot.cogs.shop import cog as shop_cog

    c = shop_cog.ShopCog(MagicMock())
    c.refresh_showcase = AsyncMock()
    pool = MagicMock()
    pool.fetchval = AsyncMock(side_effect=inserted)
    return shop_cog, c, pool


async def _run_hourly(c, shop_cog, pool, today, season={"number": 1}, times=2):
    from bot.cogs.shop import catalog

    with (
        patch.object(shop_cog, "get_pool", return_value=pool),
        patch.object(shop_cog.levels_service, "active_season", AsyncMock(return_value=season)),
        patch.object(catalog, "paris_today", return_value=today),
        patch.object(shop_cog, "announce", AsyncMock()) as announce,
        patch.object(shop_cog.requests, "expire_due", AsyncMock(return_value=[])),
    ):
        for _ in range(times):
            await c.hourly(1)
    return announce


@pytest.mark.asyncio
async def test_open_edition_is_announced_once_and_the_window_redrawn_once():
    shop_cog, c, pool = _hourly_cog(["lol2027", None])
    announce = await _run_hourly(c, shop_cog, pool, dt.date(2027, 1, 20))
    announce.assert_awaited_once()
    assert "Nouvelle saison LoL 2027" in announce.await_args.args[2] and "29/01" in announce.await_args.args[2]
    c.refresh_showcase.assert_awaited_once_with(1)


@pytest.mark.asyncio
async def test_no_edition_no_announcement():
    shop_cog, c, pool = _hourly_cog([])
    announce = await _run_hourly(c, shop_cog, pool, dt.date(2027, 3, 1))
    announce.assert_not_awaited()
    c.refresh_showcase.assert_awaited_once_with(1)  # first pass always draws


@pytest.mark.asyncio
async def test_nothing_before_the_season():
    shop_cog, c, pool = _hourly_cog([])
    announce = await _run_hourly(c, shop_cog, pool, dt.date(2027, 1, 20), season=None)
    announce.assert_not_awaited()
    c.refresh_showcase.assert_not_awaited()


@pytest.mark.asyncio
async def test_announce_posts_without_mentions():
    from bot.cogs.shop import announce as announce_mod

    channel = MagicMock()
    channel.send = AsyncMock()
    bot = MagicMock()
    bot.get_channel.return_value = channel
    with patch.object(announce_mod.levels_service, "get_config", AsyncMock(return_value={"announce_channel_id": 5})):
        await announce_mod.announce(bot, 1, "salut")
    assert channel.send.await_args.kwargs["allowed_mentions"].everyone is False
    channel.send.side_effect = RuntimeError("down")
    with patch.object(announce_mod.levels_service, "get_config", AsyncMock(return_value={"announce_channel_id": 5})):
        await announce_mod.announce(bot, 1, "salut")  # never raises


def test_catalogue_picture_lists_only_regular_items():
    from bot.cogs.shop import catalog

    assert showcase._prices("cadre") == "3 000 pièces"
    assert "lol2027" not in catalog.regular(catalog.FRAMES) and len(catalog.regular(catalog.BACKGROUNDS)) == 8


def test_banner_shows_the_edition_scene():
    from bot.cogs.shop import catalog
    from bot.render import editions

    real_frame = showcase.render.styled_frame
    with (
        patch.object(editions, "scene", wraps=editions.scene) as scene,
        patch.object(showcase.render, "styled_frame", wraps=real_frame) as frame,
    ):
        showcase.render_showcase(catalog.EDITIONS["lol2027"])
    assert scene.call_args_list[0].args[0] == "nouvel_an"
    assert any(c.kwargs.get("effect") == "flammes" or "flammes" in c.args for c in frame.call_args_list)

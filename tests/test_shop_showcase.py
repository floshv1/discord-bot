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
    salon = MagicMock(id=42, mention="#boutique")

    cog = setup_cog.SetupCog(bot)
    await cog.setup_shop.callback(cog, interaction, salon)

    assert 42 in pool.execute.await_args.args
    shop.refresh_showcase.assert_awaited_once_with(1)
    assert "#boutique" in interaction.followup.send.await_args.args[0]

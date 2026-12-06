import datetime as dt
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.cogs.profile import cog as profile_cog

SEASON = {"number": 1, "started_at": dt.datetime(2027, 1, 1, tzinfo=dt.UTC)}


def _cog(customs=None):
    bot = MagicMock()
    bot.config.guild_id = 1
    bot.cogs = {"CustomsCog": customs} if customs else {}
    return profile_cog.ProfileCog(bot)


def _member():
    m = MagicMock()
    m.id, m.display_name, m.color = 42, "Flosh", discord.Color.default()
    m.roles = []
    return m


@pytest.mark.asyncio
async def test_lolamis_down_hides_the_section():
    customs = MagicMock()
    customs.client = object()
    customs.person_of = AsyncMock(side_effect=OSError("lol-amis down"))
    rank, lane = await _cog(customs).lol_section(1, _member())
    assert (rank, lane) == (None, None)


@pytest.mark.asyncio
async def test_no_customs_no_section():
    assert await _cog().lol_section(1, _member()) == (None, None)


@pytest.mark.asyncio
async def test_linked_member_gets_rank_and_lane():
    customs = MagicMock()
    customs.client = object()
    customs.person_of = AsyncMock(return_value=SimpleNamespace(id=7, rank_label="Emeraude 2"))
    pool = MagicMock()
    pool.fetch = AsyncMock(return_value=[{"teams": {"blue": [{"person_id": 7, "lane": 1}], "red": []}}])
    with patch.object(profile_cog, "get_pool", return_value=pool):
        assert await _cog(customs).lol_section(1, _member()) == ("Emeraude 2", "Jgl")


@pytest.mark.asyncio
async def test_profile_before_the_season_is_ephemeral():
    c = _cog()
    i = MagicMock()
    i.guild_id = 1
    i.user = _member()
    i.response.send_message = AsyncMock()
    with patch.object(profile_cog.service, "active_season", AsyncMock(return_value=None)):
        await c.profile.callback(c, i, None)
    args, kwargs = i.response.send_message.await_args
    assert "grande mise à jour" in args[0] and kwargs["ephemeral"] is True


@pytest.mark.asyncio
async def test_profile_is_ephemeral():
    c = _cog()
    i = MagicMock()
    i.guild_id = 1
    i.user = _member()
    i.response.defer = AsyncMock()
    i.followup.send = AsyncMock()
    with (
        patch.object(profile_cog.service, "active_season", AsyncMock(return_value=SEASON)),
        patch.object(profile_cog.ProfileCog, "build", AsyncMock(return_value=MagicMock())),
        patch.object(profile_cog.LevelsCog, "_avatar", AsyncMock(return_value=None)),
        patch.object(profile_cog, "render_profile", return_value=b"png"),
    ):
        await c.profile.callback(c, i, None)
    assert i.response.defer.await_args.kwargs["ephemeral"] is True
    assert i.followup.send.await_args.kwargs["ephemeral"] is True


@pytest.mark.asyncio
async def test_profile_wears_the_equipped_style_when_the_shop_is_loaded():
    c = _cog()
    shop = MagicMock()
    shop.render_card = AsyncMock(return_value=b"styled")
    c.bot.cogs["ShopCog"] = shop
    i = MagicMock()
    i.guild_id = 1
    i.user = _member()
    i.response.defer = AsyncMock()
    i.followup.send = AsyncMock()
    from bot.cogs.shop.style import ProfileStyle

    style = ProfileStyle(frame="frame:neon")
    with (
        patch.object(profile_cog.service, "active_season", AsyncMock(return_value=SEASON)),
        patch.object(profile_cog.shop_service, "get_style", AsyncMock(return_value=style)),
    ):
        await c.profile.callback(c, i, None)
    args, kwargs = shop.render_card.await_args
    assert args[2] == style and kwargs["preview"] is False
    assert i.followup.send.await_args.kwargs["file"].filename == "profil.png"


@pytest.mark.asyncio
async def test_profile_has_a_collection_button_showing_the_members_champions():
    import datetime as dt

    from bot.cogs.loldle.collection import Entry

    c = _cog()
    i = MagicMock()
    i.guild_id = 1
    i.user = _member()
    i.response.defer = AsyncMock()
    i.followup.send = AsyncMock()
    with (
        patch.object(profile_cog.service, "active_season", AsyncMock(return_value=SEASON)),
        patch.object(profile_cog.ProfileCog, "build", AsyncMock(return_value=MagicMock())),
        patch.object(profile_cog.LevelsCog, "_avatar", AsyncMock(return_value=None)),
        patch.object(profile_cog, "render_profile", return_value=b"png"),
    ):
        await c.profile.callback(c, i, None)
    view = i.followup.send.await_args.kwargs["view"]
    button = next(b for b in view.children if b.label == "Collection")
    click = MagicMock()
    click.user = SimpleNamespace(id=42)
    click.response.send_message = AsyncMock()
    entries = [Entry("Ahri", dt.date(2027, 1, 2), True)]
    with patch.object(profile_cog.loldle_collection, "collection", AsyncMock(return_value=entries)) as coll:
        await button.callback(click)
    coll.assert_awaited_once_with(1, 42)
    args, kwargs = click.response.send_message.await_args
    assert "1 / " in args[0] and "1 en or" in args[0] and "Ahri" in args[0] and kwargs["ephemeral"] is True


@pytest.mark.asyncio
async def test_profile_has_an_achievements_button_when_the_cog_is_loaded():
    c = _cog()
    achievements = MagicMock()
    achievements.progress = AsyncMock(return_value="🏆 **9 / 25 débloqués**")
    c.bot.cogs["AchievementsCog"] = achievements
    i = MagicMock()
    i.guild_id = 1
    i.user = _member()
    i.response.defer = AsyncMock()
    i.followup.send = AsyncMock()
    with (
        patch.object(profile_cog.service, "active_season", AsyncMock(return_value=SEASON)),
        patch.object(profile_cog.ProfileCog, "build", AsyncMock(return_value=MagicMock())),
        patch.object(profile_cog.LevelsCog, "_avatar", AsyncMock(return_value=None)),
        patch.object(profile_cog, "render_profile", return_value=b"png"),
    ):
        await c.profile.callback(c, i, None)
    view = i.followup.send.await_args.kwargs["view"]
    button = next(b for b in view.children if b.label == "Succès")
    click = MagicMock()
    click.response.send_message = AsyncMock()
    await button.callback(click)
    achievements.progress.assert_awaited_once_with(1, 42)
    assert "9 / 25" in click.response.send_message.await_args.args[0]


@pytest.mark.asyncio
async def test_lol_section_only_loads_the_members_games():
    customs = MagicMock()
    customs.client = object()
    customs.person_of = AsyncMock(return_value=SimpleNamespace(id=7, rank_label="Emeraude 2"))
    pool = MagicMock()
    pool.fetch = AsyncMock(return_value=[])
    with patch.object(profile_cog, "get_pool", return_value=pool):
        await _cog(customs).lol_section(1, _member())
    sql, *args = pool.fetch.await_args.args
    assert "@>" in sql and '[{"person_id": 7}]' in args


@pytest.mark.asyncio
async def test_profile_error_is_reported():
    shop = MagicMock()
    shop.render_card = AsyncMock(side_effect=RuntimeError("boom"))
    c = _cog()
    c.bot.cogs = {"ShopCog": shop}
    i = MagicMock()
    i.guild_id = 1
    i.user = _member()
    i.response.defer = AsyncMock()
    i.followup.send = AsyncMock()
    with (
        patch.object(profile_cog.service, "active_season", AsyncMock(return_value=SEASON)),
        patch.object(profile_cog.shop_service, "get_style", AsyncMock()),
    ):
        await c.profile.callback(c, i, None)
    assert "❌" in i.followup.send.await_args.args[0]

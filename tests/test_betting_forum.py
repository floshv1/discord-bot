"""Betting in a forum: one post per market, archived once settled, one pinned programme post."""

import datetime as dt
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.cogs.betting import cog as betting_cog
from bot.cogs.betting import views

KICKOFF = dt.datetime(2026, 12, 5, 19, 0, tzinfo=dt.UTC)


def market(status="open", channel_id=900, message_id=900):
    return {
        "id": 1,
        "guild_id": 10,
        "status": status,
        "channel_id": channel_id,
        "message_id": message_id,
        "sport": "lol",
        "competition": "LEC",
        "home_name": "G2",
        "away_name": "Fnatic",
        "start_time": KICKOFF,
        "provider": "pandascore",
    }


def forum_post(archived=False):
    t = MagicMock(spec=discord.Thread)
    t.id = 900
    t.archived, t.locked = archived, False
    t.parent = MagicMock(spec=discord.ForumChannel)
    t.edit = AsyncMock()
    message = MagicMock()
    message.edit = AsyncMock()
    t.fetch_message = AsyncMock(return_value=message)
    return t, message


async def _refresh(m, channel):
    client = MagicMock()
    client.get_channel.return_value = channel
    with (
        patch.object(views.service, "get_market", AsyncMock(return_value=m)),
        patch.object(views.service, "get_bets", AsyncMock(return_value=[])),
        patch.object(views, "build_market_embed", return_value="E"),
        patch.object(views, "make_market_view", return_value="V"),
    ):
        await views.refresh_market_message(client, 1)


@pytest.mark.asyncio
async def test_a_settled_market_is_redrawn_then_its_post_archived():
    post, card = forum_post()
    await _refresh(market("resolved"), post)
    card.edit.assert_awaited_once()
    post.edit.assert_awaited_with(archived=True, locked=False)


@pytest.mark.asyncio
async def test_an_archived_post_is_reopened_before_its_card_is_edited():
    post, card = forum_post(archived=True)
    await _refresh(market("open"), post)
    assert post.edit.await_args_list[0].kwargs == {"archived": False}
    card.edit.assert_awaited_once()
    assert all(c.kwargs != {"archived": True, "locked": False} for c in post.edit.await_args_list)


@pytest.mark.asyncio
async def test_a_card_in_an_old_text_channel_is_edited_there_and_not_archived():
    channel = MagicMock(spec=discord.TextChannel)
    card = MagicMock()
    card.edit = AsyncMock()
    channel.fetch_message = AsyncMock(return_value=card)
    await _refresh(market("resolved", channel_id=42, message_id=77), channel)
    card.edit.assert_awaited_once()


@pytest.fixture
def cog():
    bot = MagicMock()
    bot.config.guild_id = 10
    with patch.object(betting_cog.BettingCog, "__init__", lambda self, bot: None):
        c = betting_cog.BettingCog(bot)
    c.bot = bot
    return c


def forum(thread_id=950):
    f = MagicMock(spec=discord.ForumChannel)
    f.id = 500
    f.available_tags = []
    f.guild.id = 10
    made = MagicMock()
    made.thread.id = thread_id
    made.thread.edit = AsyncMock()
    made.message.id = thread_id
    f.create_thread = AsyncMock(return_value=made)
    return f


@pytest.mark.asyncio
async def test_a_fixture_in_a_forum_becomes_a_post(cog):
    f = forum()
    fixture = MagicMock(
        external_id="x", sport="lol", competition="LEC", home_name="G2", away_name="Fnatic", start_time=KICKOFF
    )
    with (
        patch.object(betting_cog.service, "create_market", AsyncMock(return_value=1)),
        patch.object(betting_cog.service, "seed_market", AsyncMock()),
        patch.object(betting_cog.service, "get_market", AsyncMock(return_value=market())),
        patch.object(betting_cog.service, "get_bets", AsyncMock(return_value=[])),
        patch.object(betting_cog.service, "set_market_message", AsyncMock()) as store,
        patch.object(betting_cog, "build_market_embed", return_value="E"),
    ):
        assert await cog._post_fixture(f, "pandascore", fixture) is True
    f.create_thread.assert_awaited_once()
    store.assert_awaited_once_with(1, 950, 950)


@pytest.mark.asyncio
async def test_the_forum_programme_is_one_pinned_post_then_edited(cog):
    f = forum()
    guild = MagicMock()
    guild.id = 10
    guild.get_channel.return_value = f
    with (
        patch.object(betting_cog.service, "get_betting_channel", AsyncMock(return_value=500)),
        patch.object(betting_cog.service, "get_open_markets", AsyncMock(return_value=[market()])),
        patch.object(betting_cog.service, "get_forum_board", AsyncMock(return_value=None)),
        patch.object(betting_cog.service, "set_forum_board", AsyncMock()) as store,
        patch.object(betting_cog, "build_board_embed", return_value="B"),
    ):
        await cog._refresh_boards(guild)
    f.create_thread.assert_awaited_once()
    store.assert_awaited_once_with(10, 950)
    f.create_thread.return_value.thread.edit.assert_awaited_with(pinned=True)

    post, board = forum_post()
    cog.bot.get_channel.return_value = post
    f.create_thread.reset_mock()
    with (
        patch.object(betting_cog.service, "get_betting_channel", AsyncMock(return_value=500)),
        patch.object(betting_cog.service, "get_open_markets", AsyncMock(return_value=[market()])),
        patch.object(betting_cog.service, "get_forum_board", AsyncMock(return_value=900)),
        patch.object(betting_cog, "build_board_embed", return_value="B"),
    ):
        await cog._refresh_boards(guild)
    f.create_thread.assert_not_awaited()
    board.edit.assert_awaited_once()

"""/saison-admin programmer: the bot opens season 1 by itself at the chosen Paris time."""

import datetime as dt
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.levels import cog as levels_cog
from bot.cogs.levels import schedule

JAN_1 = dt.datetime(2026, 12, 31, 23, 0, tzinfo=dt.UTC)  # 01/01/2027 00:00 in Paris


def test_parse_paris_time():
    assert schedule.parse_paris("01/01/2027", "00:00") == JAN_1
    assert schedule.parse_paris("1/1/2027", "0h") == JAN_1
    assert schedule.parse_paris("1/1/2027", "20h30") == dt.datetime(2027, 1, 1, 19, 30, tzinfo=dt.UTC)
    assert schedule.parse_paris("31/02/2027", "00:00") is None
    assert schedule.parse_paris("demain", "00:00") is None


def _cog():
    bot = MagicMock()
    bot.config.guild_id = 1
    c = levels_cog.LevelsCog(bot)
    c.refresh = AsyncMock()
    c.after_launch = AsyncMock()
    c.announce_launch = AsyncMock()
    return c


async def _tick(c, *, when, now=JAN_1, season=None, result="ok"):
    guild = MagicMock()
    guild.id = 1
    with (
        patch.object(levels_cog.schedule, "get_launch", AsyncMock(return_value=when)),
        patch.object(levels_cog.schedule, "clear_launch", AsyncMock()) as clear,
        patch.object(levels_cog.schedule, "void_open_markets", AsyncMock(return_value=2)) as void,
        patch.object(levels_cog.service, "active_season", AsyncMock(return_value=season)),
        patch.object(levels_cog.seasons, "launch", AsyncMock(return_value=result)) as launch,
        patch.object(levels_cog, "utcnow", return_value=now),
    ):
        await c.run_scheduled_launch(guild)
    return clear, void, launch


@pytest.mark.asyncio
async def test_nothing_scheduled_does_nothing():
    clear, void, launch = await _tick(_cog(), when=None)
    launch.assert_not_awaited()
    void.assert_not_awaited()


@pytest.mark.asyncio
async def test_not_yet_due_does_nothing():
    clear, void, launch = await _tick(_cog(), when=JAN_1, now=JAN_1 - dt.timedelta(minutes=1))
    launch.assert_not_awaited()


@pytest.mark.asyncio
async def test_due_launch_voids_bets_then_launches_once():
    c = _cog()
    clear, void, launch = await _tick(c, when=JAN_1)
    void.assert_awaited_once()
    launch.assert_awaited_once_with(1)
    clear.assert_awaited_once_with(1)
    c.after_launch.assert_awaited_once_with(1)
    c.announce_launch.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_season_already_open_just_clears_the_schedule():
    c = _cog()
    clear, void, launch = await _tick(c, when=JAN_1, season={"number": 1})
    launch.assert_not_awaited()
    void.assert_not_awaited()
    clear.assert_awaited_once_with(1)


@pytest.mark.asyncio
async def test_a_bet_opened_in_the_same_second_retries_next_minute():
    c = _cog()
    clear, _, _ = await _tick(c, when=JAN_1, result="markets_open")
    clear.assert_not_awaited()
    c.after_launch.assert_not_awaited()


@pytest.mark.asyncio
async def test_void_open_markets_refunds_each_bet():
    bot = MagicMock()
    markets = [{"id": 3}, {"id": 4}]
    with (
        patch.object(schedule.seasons, "open_markets", AsyncMock(return_value=markets)),
        patch.object(schedule.betting_service, "void_market", AsyncMock(return_value=MagicMock(voided=True))) as void,
        patch.object(schedule, "refresh_market_message", AsyncMock()),
        patch.object(schedule, "dm_bettors", AsyncMock()) as dm,
        patch.object(schedule, "announce_result_to_staff", AsyncMock()),
        patch.object(schedule, "mark_coins_dirty"),
    ):
        assert await schedule.void_open_markets(bot, 1) == 2
    assert [c.args[0] for c in void.await_args_list] == [3, 4]
    assert dm.await_count == 2


@pytest.mark.asyncio
async def test_after_launch_publishes_the_boards_and_retires_the_old_ones():
    bot = MagicMock()
    bot.config.guild_id = 1
    rankings = MagicMock()
    rankings.activate = AsyncMock()
    bot.cogs = {"RankingsCog": rankings}
    c = levels_cog.LevelsCog(bot)
    c.refresh = AsyncMock()
    with (
        patch.object(levels_cog, "mark_coins_dirty"),
        patch.object(levels_cog, "refresh_currency_panel", AsyncMock()) as panel,
    ):
        await c.after_launch(1)
    rankings.activate.assert_awaited_once_with(1)
    panel.assert_awaited_once()


@pytest.mark.asyncio
async def test_rankings_activate_publishes_then_retires_old_boards():
    from bot.cogs.rankings import cog as rankings_cog

    bot = MagicMock()
    pool = MagicMock()
    pool.fetchval = AsyncMock(return_value=1)
    c = rankings_cog.RankingsCog(bot)
    c.refresh_boards = AsyncMock()
    with (
        patch.object(rankings_cog, "get_pool", return_value=pool),
        patch.object(rankings_cog, "retire_old_boards", AsyncMock()) as retire,
    ):
        await c.activate(1)
    c.refresh_boards.assert_awaited_once_with(1)
    retire.assert_awaited_once_with(1)


@pytest.mark.asyncio
async def test_rankings_activate_without_setup_keeps_the_old_boards():
    from bot.cogs.rankings import cog as rankings_cog

    pool = MagicMock()
    pool.fetchval = AsyncMock(return_value=None)
    c = rankings_cog.RankingsCog(MagicMock())
    with (
        patch.object(rankings_cog, "get_pool", return_value=pool),
        patch.object(rankings_cog, "retire_old_boards", AsyncMock()) as retire,
    ):
        await c.activate(1)
    retire.assert_not_awaited()


@pytest.mark.asyncio
async def test_currency_panel_is_rewritten_at_launch():
    from bot.cogs.currency import leaderboard

    message = MagicMock()
    message.edit = AsyncMock()
    channel = MagicMock()
    channel.fetch_message = AsyncMock(return_value=message)
    client = MagicMock()
    client.get_channel.return_value = channel
    pool = MagicMock()
    pool.fetchrow = AsyncMock(return_value={"channel_id": 5, "panel_message_id": 6})
    with patch.object(leaderboard, "get_pool", return_value=pool):
        await leaderboard.refresh_currency_panel(client, 1)
    assert "1,000" not in message.edit.await_args.kwargs["embed"].description

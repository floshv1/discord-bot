from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import pytest

from bot.cogs.currency import service as currency_service
from bot.cogs.levels import seasons
from bot.cogs.levels.service import XpChange


def _pool(conn):
    conn.transaction = MagicMock(
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=None), __aexit__=AsyncMock(return_value=False))
    )
    pool = MagicMock()
    pool.acquire = MagicMock(
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=conn), __aexit__=AsyncMock(return_value=False))
    )
    pool.fetch = conn.fetch
    return pool


def _conn(*, open_season=None, markets=False, last_number=0, wallets=(), ranked=()):
    conn = AsyncMock()

    async def fetchval(sql, *args):
        if "FROM seasons" in sql and "ended_at IS NULL" in sql:
            return open_season
        if "betting_markets" in sql:
            return 1 if markets else None
        if "MAX(number)" in sql:
            return last_number
        return None

    async def fetchrow(sql, *args):
        if "FROM seasons" in sql:
            return {"id": 9, "number": open_season} if open_season else None
        return None

    async def fetch(sql, *args):
        if "currency_wallets" in sql:
            return [{"user_id": u, "balance": b} for u, b in wallets]
        if "xp_members" in sql:
            return list(ranked)
        return []

    conn.fetchval.side_effect = fetchval
    conn.fetchrow.side_effect = fetchrow
    conn.fetch.side_effect = fetch
    return conn


async def _launch(conn):
    with (
        patch.object(seasons, "get_pool", return_value=_pool(conn)),
        patch.object(seasons.currency, "adjust", AsyncMock(return_value=0)) as adjust,
    ):
        result = await seasons.launch(1)
    return result, adjust


@pytest.mark.asyncio
async def test_launch_refuses_open_markets():
    conn = _conn(markets=True)
    result, adjust = await _launch(conn)
    assert result == "markets_open"
    conn.execute.assert_not_awaited()
    adjust.assert_not_awaited()


@pytest.mark.asyncio
async def test_launch_twice_is_refused():
    conn = _conn(open_season=1)
    result, adjust = await _launch(conn)
    assert result == "season_open"
    conn.execute.assert_not_awaited()
    adjust.assert_not_awaited()


@pytest.mark.asyncio
async def test_launch_race_on_the_unique_index_is_refused():
    conn = _conn()
    conn.execute.side_effect = lambda sql, *a: _raise_unique() if "INSERT INTO seasons" in sql else None
    result, _ = await _launch(conn)
    assert result == "season_open"


def _raise_unique():
    raise asyncpg.UniqueViolationError("seasons_one_open")


@pytest.mark.asyncio
async def test_reset_skips_the_house():
    conn = _conn()
    await _launch(conn)
    sql = next(c.args[0] for c in conn.fetch.await_args_list if "currency_wallets" in c.args[0])
    assert "user_id <> $2" in sql
    assert conn.fetch.await_args_list[0].args[2] == currency_service.HOUSE_USER_ID


@pytest.mark.asyncio
async def test_reset_writes_a_ledger_line_per_wallet():
    conn = _conn(wallets=[(42, 1000), (43, 250)])
    result, adjust = await _launch(conn)
    assert result == "ok"
    assert [(c.kwargs["user_id"], c.kwargs["amount"], c.kwargs["reason"]) for c in adjust.await_args_list] == [
        (42, -1000, "season_reset:1"),
        (43, -250, "season_reset:1"),
    ]


@pytest.mark.asyncio
async def test_first_launch_wipes_all_xp():
    conn = _conn()
    await _launch(conn)
    sqls = [c.args[0] for c in conn.execute.await_args_list]
    assert any("DELETE FROM xp_members" in s for s in sqls)
    assert any("DELETE FROM xp_voice_days" in s for s in sqls)
    assert any("INSERT INTO seasons" in s for s in sqls)


async def _finish(conn):
    with (
        patch.object(seasons, "get_pool", return_value=_pool(conn)),
        patch.object(seasons.currency, "adjust", AsyncMock(return_value=0)) as adjust,
    ):
        result = await seasons.finish(1)
    return result, adjust


@pytest.mark.asyncio
async def test_finish_keeps_global_xp():
    conn = _conn(open_season=1, ranked=[{"user_id": 42, "season_xp": 500, "rank": 1}])
    result, _ = await _finish(conn)
    assert result == 1
    sqls = [c.args[0] for c in conn.execute.await_args_list]
    resets = [s for s in sqls if "UPDATE xp_members" in s]
    assert resets and all("global_xp" not in s for s in resets)
    assert not any("DELETE FROM xp_members" in s for s in sqls)


@pytest.mark.asyncio
async def test_finish_freezes_results_and_opens_the_next_season():
    conn = _conn(open_season=1, ranked=[{"user_id": 42, "season_xp": 500, "rank": 1}], wallets=[(42, 300)])
    _, adjust = await _finish(conn)
    rows = conn.executemany.await_args.args[1]
    assert rows == [(1, 1, 42, 2, 1, 500)]  # 500 XP = level 2
    assert adjust.await_args.kwargs["reason"] == "season_reset:2"
    assert any("INSERT INTO seasons" in c.args[0] and 2 in c.args for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_finish_refuses_open_markets():
    conn = _conn(open_season=1, markets=True)
    result, adjust = await _finish(conn)
    assert result is None
    conn.execute.assert_not_awaited()
    adjust.assert_not_awaited()


@pytest.mark.asyncio
async def test_finish_without_a_season_does_nothing():
    result, _ = await _finish(_conn())
    assert result is None


def test_new_wallet_starts_at_zero():
    assert currency_service.STARTING_BALANCE == 0


@pytest.mark.asyncio
async def test_xp_admin_never_goes_below_zero():
    from bot.cogs.levels import cog as levels_cog

    conn = AsyncMock()
    bot = MagicMock()
    bot.config.guild_id = 1
    c = levels_cog.LevelsCog(bot)
    c.apply = AsyncMock()
    change = XpChange(42, 3, 0, 3, 0)
    with (
        patch.object(levels_cog, "get_pool", return_value=_pool(conn)),
        patch.object(levels_cog.service, "add_xp", AsyncMock(return_value=change)) as add,
    ):
        result = await c.admin_adjust(MagicMock(id=1), 42, -5000, author_id=7, motif="test")
    assert add.await_args.args[1:] == (1, 42, -5000)
    assert result == change
    c.apply.assert_awaited()


def test_currency_panel_no_longer_promises_a_starting_balance():
    from bot.cogs.currency.embeds import build_panel_embed

    text = build_panel_embed().description
    assert "1,000" not in text and "starts with" not in text


async def _run_season_command(name, result):
    from bot.cogs.levels import cog as levels_cog

    bot = MagicMock()
    bot.config.guild_id = 1
    rankings = MagicMock()
    rankings.refresh_boards = AsyncMock()
    rankings.activate = AsyncMock()
    bot.cogs = {"RankingsCog": rankings}
    c = levels_cog.LevelsCog(bot)
    c._confirm = AsyncMock(return_value=True)
    c.refresh = AsyncMock()
    i = MagicMock()
    i.guild_id = 1
    i.edit_original_response = AsyncMock()
    with (
        patch.object(levels_cog.seasons, "launch", AsyncMock(return_value=result)),
        patch.object(levels_cog.seasons, "finish", AsyncMock(return_value=result)),
        patch.object(levels_cog.seasons, "open_markets", AsyncMock(return_value=[])),
        patch.object(levels_cog, "mark_coins_dirty") as dirty,
        patch.object(levels_cog.schedule, "clear_launch", AsyncMock()),
        patch.object(levels_cog, "refresh_currency_panel", AsyncMock()),
    ):
        await getattr(c, name).callback(c, i)
    return (rankings.activate if name == "season_launch" else rankings.refresh_boards), dirty


@pytest.mark.asyncio
async def test_launch_redraws_the_boards_at_once():
    boards, dirty = await _run_season_command("season_launch", "ok")
    boards.assert_awaited_once_with(1)
    dirty.assert_called_once()


@pytest.mark.asyncio
async def test_finish_redraws_the_boards_at_once():
    boards, dirty = await _run_season_command("season_finish", 1)
    boards.assert_awaited_once_with(1)
    dirty.assert_called_once()


@pytest.mark.asyncio
async def test_refused_launch_redraws_nothing():
    boards, dirty = await _run_season_command("season_launch", "markets_open")
    boards.assert_not_awaited()
    dirty.assert_not_called()


@pytest.mark.asyncio
async def test_finish_keeps_todays_voice_minutes():
    # Wiping today's count would hand out a second "full rate" voice allowance the day of `terminer`.
    conn = _conn(open_season=1, ranked=[])
    await _finish(conn)
    deletes = [c for c in conn.execute.await_args_list if "DELETE FROM xp_voice_days" in c.args[0]]
    assert deletes and all("day < $2" in c.args[0] for c in deletes)

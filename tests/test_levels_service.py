import datetime as dt
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.levels import service
from bot.cogs.levels.service import XpChange


@pytest.mark.asyncio
async def test_add_xp_reports_levels_before_and_after():
    conn = AsyncMock()
    conn.fetchrow.return_value = {"old_season": 180, "season_xp": 220, "old_global": 180, "global_xp": 220}

    change = await service.add_xp(conn, 1, 42, 40)

    assert change == XpChange(user_id=42, old_season=0, new_season=1, old_global=0, new_global=1)
    assert conn.fetchrow.await_args.args[1:] == (1, 42, 40)


@pytest.mark.asyncio
async def test_add_xp_never_goes_below_zero_in_sql():
    conn = AsyncMock()
    conn.fetchrow.return_value = {"old_season": 0, "season_xp": 0, "old_global": 0, "global_xp": 0}
    await service.add_xp(conn, 1, 42, -500)
    assert "GREATEST(0" in conn.fetchrow.await_args.args[0]


@pytest.mark.asyncio
async def test_voice_minute_returns_the_index_before_increment():
    conn = AsyncMock()
    conn.fetchval.return_value = 1
    assert await service.voice_minute(conn, 1, 42, dt.date(2027, 1, 5)) == 0


@pytest.mark.asyncio
async def test_rank_of_unknown_member_is_none():
    pool = MagicMock()
    pool.fetchrow = AsyncMock(return_value=None)
    with patch.object(service, "get_pool", return_value=pool):
        assert await service.rank_of(1, 42, "season_xp") is None


@pytest.mark.asyncio
async def test_rank_of_rejects_unknown_columns():
    with pytest.raises(ValueError):
        await service.rank_of(1, 42, "balance; DROP TABLE x")


@pytest.mark.asyncio
async def test_member_xp_defaults_to_zero():
    pool = MagicMock()
    pool.fetchrow = AsyncMock(return_value=None)
    with patch.object(service, "get_pool", return_value=pool):
        assert await service.member_xp(1, 42) == (0, 0)


def test_migration_037_parses():
    pglast = pytest.importorskip("pglast")
    sql = Path("bot/db/migrations/037_levels.sql").read_text(encoding="utf-8")
    assert len(pglast.parse_sql(sql)) >= 5


@pytest.mark.asyncio
async def test_paid_levels_reads_the_season_prefix_only():
    conn = AsyncMock()
    conn.fetch.return_value = [{"reason": "level_reward:2:5"}, {"reason": "level_reward:2:12"}]
    assert await service.paid_levels(conn, 42, 2) == {5, 12}
    assert conn.fetch.await_args.args[1:] == (42, "level_reward:2:%")

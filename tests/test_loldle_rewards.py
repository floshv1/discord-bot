import datetime as dt
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.loldle import rewards

D = dt.date(2027, 1, 10)


def test_reward_by_tries_and_streak():
    assert rewards.reward(3, 0) == 150
    assert rewards.reward(6, 0) == 100
    assert rewards.reward(7, 0) == 50
    assert rewards.reward(4, 5) == 150
    assert rewards.reward(2, 30) == 250


def test_streak_before_counts_consecutive_days():
    days = [D - dt.timedelta(days=n) for n in (3, 2, 1)]
    assert rewards.streak_before(days, D) == 3
    assert rewards.streak_before(days[:2], D) == 0
    assert rewards.streak_before([*days, D], D) == 3  # today itself does not count


SEASON = {"number": 1, "started_at": dt.datetime(2027, 1, 8, 12, tzinfo=dt.UTC)}


def _pool(unpaid, won_days, paid=False):
    conn = AsyncMock()
    conn.transaction = MagicMock(
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=None), __aexit__=AsyncMock(return_value=False))
    )
    pool = MagicMock()
    pool.acquire = MagicMock(
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=conn), __aexit__=AsyncMock(return_value=False))
    )

    async def fetch(sql, *args):
        return unpaid if "NOT EXISTS" in sql else won_days

    pool.fetch = AsyncMock(side_effect=fetch)
    return pool


async def _sweep(pool, season=SEASON, paid=False):
    with (
        patch.object(rewards, "get_pool", return_value=pool),
        patch.object(rewards.levels_service, "active_season", AsyncMock(return_value=season)),
        patch.object(rewards.levels_service, "already_paid", AsyncMock(return_value=paid)),
        patch.object(rewards.currency, "get_balance_locked", AsyncMock(return_value=0)),
        patch.object(rewards.currency, "adjust", AsyncMock(return_value=0)) as adjust,
    ):
        paid_out = await rewards.sweep(1)
    return paid_out, adjust


@pytest.mark.asyncio
async def test_sweep_pays_each_win_once():
    unpaid = [{"user_id": 42, "day": dt.date(2027, 1, 9), "tries": 2}]
    won = [{"user_id": 42, "day": dt.date(2027, 1, 8)}, {"user_id": 42, "day": dt.date(2027, 1, 9)}]
    paid_out, adjust = await _sweep(_pool(unpaid, won))
    assert paid_out == [(42, 160)]
    assert adjust.await_args.kwargs["reason"] == "loldle_win:2027-01-09"
    # Another sweep racing this one finds the ledger line under the wallet lock and pays nothing.
    paid_out, adjust = await _sweep(_pool(unpaid, won), paid=True)
    assert paid_out == []
    adjust.assert_not_awaited()


@pytest.mark.asyncio
async def test_wins_before_the_season_are_not_paid():
    pool = _pool([], [])
    await _sweep(pool)
    # A win at 10:00 on launch day, before a launch at 20:00, belongs to the old economy.
    sql, *args = pool.fetch.await_args_list[0].args
    assert "solved_at >= $2" in sql and args[1] == SEASON["started_at"]


@pytest.mark.asyncio
async def test_no_season_pays_nothing():
    pool = _pool([{"user_id": 42, "day": D, "tries": 1}], [])
    paid_out, adjust = await _sweep(pool, season=None)
    assert paid_out == []
    adjust.assert_not_awaited()

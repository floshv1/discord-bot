from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.birthday.cog import claim_wishes_day


async def _claim(returned_row):
    pool = MagicMock()
    pool.fetchrow = AsyncMock(return_value=returned_row)
    with patch("bot.cogs.birthday.cog.get_pool", return_value=pool):
        result = await claim_wishes_day(guild_id=1, today=date(2026, 7, 11))
    return result, pool


@pytest.mark.asyncio
async def test_a_new_day_is_claimed_and_wishes_go_out():
    # An UPDATE (xmax != 0) — we had announced before, and today is newer.
    claimed, _ = await _claim({"inserted": False})
    assert claimed is True


@pytest.mark.asyncio
async def test_a_day_already_announced_cannot_be_claimed_again():
    # The guard against double-wishing when a restart lands inside the midnight minute.
    claimed, _ = await _claim(None)
    assert claimed is False


@pytest.mark.asyncio
async def test_the_very_first_boot_seeds_the_day_instead_of_blasting_wishes():
    # A fresh INSERT means this guild has never announced. Installing the bot at 3pm must
    # not immediately fire birthday wishes at the channel — start from the next midnight.
    claimed, _ = await _claim({"inserted": True})
    assert claimed is False


@pytest.mark.asyncio
async def test_claim_is_a_single_atomic_statement():
    # Two ticks racing must not both win, so the check and the write cannot be separate.
    _, pool = await _claim({"inserted": False})
    sql = pool.fetchrow.call_args[0][0]
    assert "ON CONFLICT" in sql
    assert "RETURNING" in sql
    assert pool.fetchrow.await_count == 1


@pytest.mark.asyncio
async def test_birthday_pays_once_per_year():
    from bot.cogs.birthday import cog as birthday_cog

    conn = AsyncMock()
    conn.transaction = MagicMock(
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=None), __aexit__=AsyncMock(return_value=False))
    )
    pool = MagicMock()
    pool.acquire = MagicMock(
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=conn), __aexit__=AsyncMock(return_value=False))
    )

    async def pay(paid):
        with (
            patch.object(birthday_cog, "get_pool", return_value=pool),
            patch.object(birthday_cog.levels_service, "active_season", AsyncMock(return_value={"number": 1})),
            patch.object(birthday_cog.levels_service, "already_paid", AsyncMock(return_value=paid)),
            patch.object(birthday_cog.currency_service, "get_balance_locked", AsyncMock(return_value=0)),
            patch.object(birthday_cog.currency_service, "adjust", AsyncMock(return_value=500)) as adjust,
        ):
            result = await birthday_cog.pay_birthday(1, 42, 2027)
        return result, adjust

    result, adjust = await pay(False)
    assert result is True
    assert adjust.await_args.kwargs["amount"] == 500 and adjust.await_args.kwargs["reason"] == "birthday:2027"
    result, adjust = await pay(True)
    assert result is False
    adjust.assert_not_awaited()


@pytest.mark.asyncio
async def test_birthday_pays_nothing_before_the_season():
    from bot.cogs.birthday import cog as birthday_cog

    with patch.object(birthday_cog.levels_service, "active_season", AsyncMock(return_value=None)):
        assert await birthday_cog.pay_birthday(1, 42, 2027) is False

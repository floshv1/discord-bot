from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.cogs.shop import service

HOUSE = service.HOUSE_USER_ID


@pytest.fixture
def bank(monkeypatch):
    state = {"balances": {1: 10_000, 2: 0, 9: 50, HOUSE: 50_000}, "ledger": [], "locks": [], "today": 0}

    @asynccontextmanager
    async def tx():
        yield MagicMock()

    async def lock(conn, guild_id, user_id):
        state["locks"].append(user_id)
        return state["balances"].get(user_id, 0)

    async def adjust(conn, *, guild_id, user_id, amount, reason):
        state["balances"][user_id] = state["balances"].get(user_id, 0) + amount
        state["ledger"].append((user_id, amount, reason))
        return state["balances"][user_id]

    async def gifted_today(conn, guild_id, user_id):
        return state["today"]

    monkeypatch.setattr(service, "_transaction", tx)
    monkeypatch.setattr(service, "_lock_balance", lock)
    monkeypatch.setattr(service.currency_service, "adjust", adjust)
    monkeypatch.setattr(service, "_gifted_today", gifted_today)
    monkeypatch.setattr(service, "_season_open", AsyncMock(return_value=True))
    return state


async def test_tax_is_paid_by_the_giver(bank):
    result = await service.give(1, 1, 2, 500)
    assert result.ok and result.tax == 25 and result.balance == 10_000 - 525
    assert bank["balances"][2] == 500 and bank["balances"][HOUSE] == 50_025
    assert sorted(bank["ledger"]) == sorted(
        [(1, -500, "gift_out:2"), (1, -25, "gift_tax"), (2, 500, "gift_in:1"), (HOUSE, 25, "gift_tax")]
    )


async def test_tax_rounds_up():
    assert service.gift_tax(101) == 6 and service.gift_tax(100) == 5


async def test_minimum_and_daily_cap(bank):
    assert (await service.give(1, 1, 2, 99)).reason == "minimum"
    bank["today"] = 4_800
    capped = await service.give(1, 1, 2, 300)
    assert capped.reason == "cap" and capped.left_today == 200
    assert (await service.give(1, 1, 2, 200)).ok


async def test_cannot_give_to_self_or_house(bank):
    assert (await service.give(1, 1, 1, 500)).reason == "invalid"
    assert (await service.give(1, 1, HOUSE, 500)).reason == "invalid"
    assert (await service.give(1, HOUSE, 2, 500)).reason == "invalid"
    assert bank["ledger"] == []


async def test_wallets_locked_in_id_order(bank):
    await service.give(1, 9, 2, 100)
    assert bank["locks"][:2] == [2, 9]


async def test_not_enough_coins(bank):
    result = await service.give(1, 9, 2, 100)  # 100 + 5 of tax, has 50
    assert result.reason == "funds" and bank["ledger"] == []


async def test_give_command_refuses_bots():
    from bot.cogs.shop import cog as shop_cog

    c = shop_cog.ShopCog(MagicMock())
    i = MagicMock()
    i.response.send_message = AsyncMock()
    target = MagicMock()
    target.bot = True
    await c.give.callback(c, i, target, 500)
    assert "bot" in i.response.send_message.await_args.args[0]

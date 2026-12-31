from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.shop import service
from bot.cogs.shop.style import ProfileStyle


@pytest.fixture
def shop(monkeypatch):
    state = {"inventory": {(2, "frame:neon"): 1}, "ledger": [], "style": ProfileStyle(frame="frame:neon")}

    @asynccontextmanager
    async def tx():
        yield MagicMock()

    async def insert(conn, guild_id, user_id, item, gifted_by):
        if state["inventory"].get((user_id, item.key)):
            return False
        state["inventory"][(user_id, item.key)] = 1
        return True

    async def remove(conn, guild_id, user_id, key):
        if not state["inventory"].get((user_id, key)):
            return False
        state["inventory"][(user_id, key)] -= 1
        return True

    async def adjust(conn, *, guild_id, user_id, amount, reason):
        state["ledger"].append((user_id, amount, reason))
        return 0

    async def set_style(guild_id, user_id, style, *, conn=None):
        state["style"] = style

    monkeypatch.setattr(service, "_transaction", tx)
    monkeypatch.setattr(service, "_lock_balance", AsyncMock(return_value=0))
    monkeypatch.setattr(service, "_insert_item", insert)
    monkeypatch.setattr(service, "_remove_item", remove)
    monkeypatch.setattr(service.currency_service, "adjust", adjust)
    monkeypatch.setattr(service, "get_style", AsyncMock(side_effect=lambda g, u: state["style"]))
    monkeypatch.setattr(service, "_store_style", set_style)
    return state


async def test_refund_removes_and_credits(shop):
    assert await service.refund(1, 2, "frame:neon") == 3000
    assert shop["inventory"][(2, "frame:neon")] == 0
    assert shop["ledger"] == [(2, 3000, "shop_refund:frame:neon")]
    assert shop["style"].frame is None  # no longer worn
    assert await service.refund(1, 2, "frame:neon") is None  # nothing left to refund


async def test_admin_gift_debits_nobody(shop):
    assert await service.admin_grant(1, 3, "title:stratege") is True
    assert shop["inventory"][(3, "title:stratege")] == 1 and shop["ledger"] == []
    assert await service.admin_grant(1, 3, "title:stratege") is False  # already owned
    assert await service.admin_grant(1, 3, "nope") is False


async def test_admin_remove_takes_back_without_money(shop):
    assert await service.admin_remove(1, 2, "frame:neon") is True
    assert shop["ledger"] == [] and shop["style"].frame is None


async def test_admin_command_answers_privately_and_logs():
    from bot.cogs.shop import cog as shop_cog

    c = shop_cog.ShopCog(MagicMock())
    i = MagicMock()
    i.guild_id, i.user = 1, SimpleNamespace(id=9)
    i.guild.get_member = MagicMock(return_value=None)
    i.response.send_message = AsyncMock()
    member = SimpleNamespace(id=2, mention="<@2>", display_name="Mika")
    with (
        patch.object(shop_cog.service, "refund", AsyncMock(return_value=3000)),
        patch.object(shop_cog.logger, "info") as log,
    ):
        await c.admin_refund.callback(c, i, member, "frame:neon")
    assert "3 000" in i.response.send_message.await_args.args[0]
    assert i.response.send_message.await_args.kwargs["ephemeral"] is True
    assert "refund" in log.call_args.args[0]

"""The shop service against an in-memory fake of its few SQL helpers.

The fake keeps one asyncio.Lock per wallet, held from `lock_balance` to the end of the transaction,
like Postgres' FOR UPDATE: that is what makes a double click debit once."""

import asyncio
from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from bot.cogs.shop import service
from bot.cogs.shop.style import ProfileStyle


class FakeDB:
    def __init__(self, balances: dict[int, int], inventory: dict[int, dict[str, int]] | None = None):
        self.balances = dict(balances)
        self.inventory: dict[int, dict[str, int]] = defaultdict(dict, inventory or {})
        self.ledger: list[tuple[int, int, str]] = []
        self.locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.season_open = True

    @asynccontextmanager
    async def transaction(self):
        conn = FakeConn(self)
        try:
            yield conn
        except BaseException:
            for undo in reversed(conn.undo):  # like Postgres: roll back this transaction's writes only
                undo()
            raise
        finally:
            for lock in conn.held:
                lock.release()


class FakeConn:
    def __init__(self, db: FakeDB):
        self.db = db
        self.held: list[asyncio.Lock] = []
        self.undo: list = []


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB({1: 10_000, 2: 500, 3: 0})

    async def lock_balance(conn, guild_id, user_id):
        lock = conn.db.locks[user_id]
        await lock.acquire()
        conn.held.append(lock)
        await asyncio.sleep(0)  # let a concurrent checkout run up to its own lock
        return conn.db.balances.get(user_id, 0)

    async def adjust(conn, *, guild_id, user_id, amount, reason):
        d = conn.db
        d.balances[user_id] = d.balances.get(user_id, 0) + amount
        d.ledger.append((user_id, amount, reason))
        conn.undo.append(lambda: (d.balances.__setitem__(user_id, d.balances[user_id] - amount), d.ledger.pop()))
        return d.balances[user_id]

    async def owned_rows(conn, guild_id, user_id):
        return dict(conn.db.inventory[user_id])

    async def insert_item(conn, guild_id, user_id, item, gifted_by):
        inv = conn.db.inventory[user_id]
        before = inv.get(item.key, 0)
        if (item.kind == "permanent" and before) or before >= item.max_stack:
            return False
        inv[item.key] = before + 1
        conn.undo.append(lambda: inv.pop(item.key) if before == 0 else inv.__setitem__(item.key, before))
        return True

    async def season_open(guild_id):
        return fake.season_open

    monkeypatch.setattr(service, "_transaction", lambda: fake.transaction())
    monkeypatch.setattr(service, "_lock_balance", lock_balance)
    monkeypatch.setattr(service.currency_service, "adjust", adjust)
    monkeypatch.setattr(service, "_owned_rows", owned_rows)
    monkeypatch.setattr(service, "_insert_item", insert_item)
    monkeypatch.setattr(service, "_season_open", season_open)
    return fake


async def test_checkout_debits_the_total_and_one_ledger_line_per_item(db):
    result = await service.checkout(1, 1, ["frame:neon", "title:stratege"])
    assert result.ok and result.total == 4000 and result.balance == 6000
    assert db.ledger == [(1, -3000, "shop:frame:neon"), (1, -1000, "shop:title:stratege")]
    assert db.inventory[1] == {"frame:neon": 1, "title:stratege": 1}


async def test_checkout_refuses_when_one_item_is_already_owned(db):
    db.inventory[1] = {"frame:neon": 1}
    result = await service.checkout(1, 1, ["title:stratege", "frame:neon"])
    assert not result.ok and result.reason == "owned" and result.items == ["frame:neon"]
    assert db.balances[1] == 10_000 and db.ledger == []


async def test_checkout_refuses_without_funds(db):
    result = await service.checkout(1, 2, ["frame:neon"])
    assert (result.ok, result.reason, result.total, result.balance) == (False, "funds", 3000, 500)
    assert db.balances[2] == 500 and db.ledger == [] and db.inventory[2] == {}


async def test_concurrent_checkout_debits_once(db):
    a, b = await asyncio.gather(service.checkout(1, 1, ["frame:neon"]), service.checkout(1, 1, ["frame:neon"]))
    assert sorted((a.reason, b.reason)) == ["ok", "owned"]
    assert db.balances[1] == 7000 and len(db.ledger) == 1


async def test_buying_a_base_color_grants_all_eight(db):
    assert (await service.checkout(1, 1, ["color:menthe"])).ok
    owned = service.expand(db.inventory[1])
    assert {f"color:{s}" for s in service.catalog.COLORS} <= set(owned)
    again = await service.checkout(1, 1, ["color:rose"])
    assert again.reason == "owned"


async def test_badge_slot_5_needs_slot_4_unless_in_the_same_cart(db):
    assert (await service.checkout(1, 1, ["badge_slot:5"])).reason == "requires"
    assert (await service.checkout(1, 1, ["badge_slot:4", "badge_slot:5"])).ok


async def test_streak_freezes_stack_up_to_three(db):
    for _ in range(3):
        assert (await service.checkout(1, 1, ["streak_freeze"])).ok
    assert (await service.checkout(1, 1, ["streak_freeze"])).reason == "stack"
    assert db.inventory[1]["streak_freeze"] == 3


async def test_gift_lands_in_the_recipient_inventory(db):
    result = await service.checkout(1, 1, ["frame:dore"], recipient_id=2)
    assert result.ok
    assert db.inventory[2] == {"frame:dore": 1} and db.inventory[1] == {}
    assert db.ledger == [(1, -3000, "shop_gift:frame:dore:2")]


async def test_gift_checks_what_the_recipient_owns(db):
    db.inventory[2] = {"frame:dore": 1}
    assert (await service.checkout(1, 1, ["frame:dore"], recipient_id=2)).reason == "owned"


async def test_house_cannot_buy_or_receive(db):
    assert (await service.checkout(1, 0, ["frame:neon"])).reason == "invalid"
    assert (await service.checkout(1, 1, ["frame:neon"], recipient_id=0)).reason == "invalid"
    assert (await service.checkout(1, 1, ["frame:neon"], recipient_id=1)).reason == "invalid"


async def test_unknown_item_is_refused(db):
    assert (await service.checkout(1, 1, ["frame:inexistant"])).reason == "invalid"


async def test_shop_closed_without_a_season(db):
    db.season_open = False
    assert (await service.checkout(1, 1, ["frame:neon"])).reason == "closed"


async def test_delivery_failure_rolls_everything_back(db):
    async def deliver(conn):
        raise RuntimeError("Discord said no")

    result = await service.checkout(1, 1, ["color:menthe"], deliver=deliver)
    assert (result.ok, result.reason) == (False, "delivery")
    assert db.balances[1] == 10_000 and db.ledger == [] and db.inventory[1] == {}


async def test_consume_takes_one_and_refuses_at_zero():
    conn = AsyncMock()
    conn.fetchval.side_effect = [0, None]  # quantity left after the update, then no row matched
    assert await service.consume(conn, 1, 1, "streak_freeze") is True
    assert await service.consume(conn, 1, 1, "streak_freeze") is False
    assert "quantity > 0" in conn.fetchval.await_args.args[0]


def test_set_style_refuses_an_item_not_owned():
    owned = service.expand({"frame:neon": 1})
    service.check_style(ProfileStyle(frame="frame:neon"), owned, collection=set())
    with pytest.raises(ValueError):
        service.check_style(ProfileStyle(frame="frame:dore"), owned, collection=set())
    with pytest.raises(ValueError):
        service.check_style(ProfileStyle(background="splash:Ahri"), owned, collection={"Zed"})
    service.check_style(ProfileStyle(background="splash:Ahri"), owned, collection={"Ahri"})


def test_accent_choice_needs_the_accent_item():
    with pytest.raises(ValueError):
        service.check_style(ProfileStyle(accent="accent:menthe"), {}, collection=set())
    service.check_style(ProfileStyle(accent="accent:menthe"), {"accent": 1}, collection=set())


def test_badges_are_limited_by_slots():
    three = ("a", "b", "c")
    service.check_style(ProfileStyle(badges=three), {}, collection=set())
    with pytest.raises(ValueError):
        service.check_style(ProfileStyle(badges=(*three, "d")), {}, collection=set())
    service.check_style(ProfileStyle(badges=(*three, "d")), {"badge_slot:4": 1}, collection=set())


def test_migration_039_parses():
    pglast = pytest.importorskip("pglast")
    sql = Path("bot/db/migrations/039_shop.sql").read_text(encoding="utf-8")
    assert len(pglast.parse_sql(sql)) >= 8


async def test_checkout_refuses_an_edition_out_of_its_window(db):
    import datetime as dt
    from unittest.mock import patch

    from bot.cogs.shop import catalog

    with patch.object(catalog, "paris_today", return_value=dt.date(2027, 2, 1)):
        result = await service.checkout(1, 1, ["frame:lol2027"])
        gift = await service.checkout(1, 1, ["title:lol2027"], recipient_id=2)
    assert result.reason == "unavailable" and gift.reason == "unavailable" and db.ledger == []
    with patch.object(catalog, "paris_today", return_value=dt.date(2027, 1, 20)):
        assert (await service.checkout(1, 1, ["pack:lol2027"])).ok

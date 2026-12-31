"""Requests checked by a moderator: custom title, custom role, featured post (lot 3b)."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.shop import catalog, fitting, service
from bot.cogs.shop.style import ProfileStyle, resolve

# --- the custom title, worn like any other ---------------------------------------------------------


def test_custom_title_resolves_to_its_text():
    style = ProfileStyle(title=catalog.CUSTOM_TITLE, custom_title="Le Roi")
    assert resolve(style).title == "Le Roi"


def test_custom_title_without_text_is_no_title():
    assert resolve(ProfileStyle(title=catalog.CUSTOM_TITLE)).title is None


def test_custom_title_is_an_item_sold_only_on_request():
    item = catalog.BY_KEY[catalog.CUSTOM_TITLE]
    assert (item.category, item.price, item.on_request) == ("titre", 8000, True)


def test_custom_title_is_never_sold_directly():
    refused = service.validate([catalog.BY_KEY[catalog.CUSTOM_TITLE]], {})
    assert refused is not None and refused.reason == "request"


def test_shop_pages_hide_the_custom_title():
    _, pages = fitting.page_items("titre", 0)
    keys = [item.key for page in range(pages) for item in fitting.page_items("titre", page)[0]]
    assert keys and catalog.CUSTOM_TITLE not in keys


def _title_values(owned, custom_title=None, owned_only=False):
    options = fitting.slot_options("title", owned, [], None, owned_only=owned_only, custom_title=custom_title)
    return options


def test_fitting_offers_the_custom_title_to_its_owner():
    options = _title_values({catalog.CUSTOM_TITLE: 1}, "Le Roi", owned_only=True)
    labels = {value: label for label, value, _ in options}
    assert labels[catalog.CUSTOM_TITLE].startswith("✍️ Le Roi")
    assert catalog.CUSTOM_TITLE not in {v for _, v, _ in _title_values({}, "Le Roi")}
    assert catalog.CUSTOM_TITLE not in {v for _, v, _ in _title_values({catalog.CUSTOM_TITLE: 1}, None)}


def test_title_menu_stays_within_25():
    owned = {item.key: 1 for item in catalog.ITEMS}
    assert len(_title_values(owned, "Le Roi")) <= 25


@pytest.mark.asyncio
async def test_get_style_carries_the_custom_title():
    pool = MagicMock()
    pool.fetchrow = AsyncMock(return_value=None)
    pool.fetchval = AsyncMock(return_value="Le Roi")
    with patch.object(service, "get_pool", return_value=pool):
        style = await service.get_style(1, 7)
    assert style.custom_title == "Le Roi"


@pytest.mark.asyncio
async def test_looks_resolve_the_custom_title():
    pool = MagicMock()
    row = {"user_id": 7, "background": None, "frame": None, "title": catalog.CUSTOM_TITLE, "color": None,
           "accent": None, "badges": [], "custom_title": "Le Roi"}  # fmt: skip
    pool.fetch = AsyncMock(return_value=[row])
    with patch.object(service, "get_pool", return_value=pool):
        looks = await service.looks(1, [7])
    assert looks[7].title == "Le Roi"


# --- the requests service ---------------------------------------------------------------------------

import asyncio  # noqa: E402
import datetime as dt  # noqa: E402
from collections import defaultdict  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

from bot.cogs.shop import requests  # noqa: E402

PARIS = ZoneInfo("Europe/Paris")
NOW = dt.datetime(2027, 1, 20, 12, 0, tzinfo=dt.UTC)  # a Wednesday


@pytest.mark.parametrize(
    ("kind", "fields", "reason"),
    [
        ("title", {"texte": "x" * 21}, "length"),
        ("title", {"texte": "   "}, "empty"),
        ("role", {"nom": "Roi", "couleur": "rouge"}, "color"),
        ("role", {"nom": "n" * 33, "couleur": "#ff0000"}, "length"),
        ("feature", {"titre": "Ma vidéo", "lien": "ftp://x.fr", "texte": "", "image": ""}, "link"),
        ("feature", {"titre": "Ma vidéo", "lien": "", "texte": "", "image": "javascript:alert(1)"}, "image"),
        ("feature", {"titre": "", "lien": "", "texte": "", "image": ""}, "empty"),
        ("feature", {"titre": "ok", "lien": "", "texte": "t" * 301, "image": ""}, "length"),
    ],
)
def test_clean_rejects_bad_fields(kind, fields, reason):
    with pytest.raises(requests.RequestError) as err:
        requests.clean(kind, fields)
    assert err.value.reason == reason


def test_clean_normalises_the_colour_and_trims():
    assert requests.clean("role", {"nom": " Roi ", "couleur": "#FF8800"}) == {"nom": "Roi", "couleur": "#ff8800"}
    assert requests.clean("role", {"nom": "Roi", "couleur": "ff8800"})["couleur"] == "#ff8800"
    feature = requests.clean(
        "feature", {"titre": "Ma vidéo", "lien": "https://youtu.be/x", "texte": "", "image": "http://i.png"}
    )
    assert feature == {"titre": "Ma vidéo", "lien": "https://youtu.be/x", "texte": "", "image": "http://i.png"}


def test_week_start_is_monday_in_paris():
    sunday_late = dt.datetime(2027, 1, 24, 23, 30, tzinfo=PARIS)
    monday_early = dt.datetime(2027, 1, 25, 0, 10, tzinfo=PARIS)
    assert requests.week_start(sunday_late) == dt.datetime(2027, 1, 18, tzinfo=PARIS)
    assert requests.week_start(monday_early) == dt.datetime(2027, 1, 25, tzinfo=PARIS)


def test_kinds_match_the_design():
    assert {k: v.price for k, v in requests.KINDS.items()} == {"title": 8000, "role": 15000, "feature": 1500}
    assert requests.EXPIRY == dt.timedelta(hours=48)


class FakeStore:
    def __init__(self, balances):
        self.balances = dict(balances)
        self.ledger: list[tuple[int, int, str]] = []
        self.requests: dict[int, dict] = {}
        self.wallet_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.request_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.season_open = True
        self.titles: dict[int, str] = {}
        self.inventory: dict[int, set[str]] = defaultdict(set)

    @asynccontextmanager
    async def transaction(self):
        conn = FakeConn(self)
        try:
            yield conn
        except BaseException:
            for undo in reversed(conn.undo):
                undo()
            raise
        finally:
            for lock in conn.held:
                lock.release()


class FakeConn:
    def __init__(self, store):
        self.db = store
        self.held: list[asyncio.Lock] = []
        self.undo: list = []


@pytest.fixture
def store(monkeypatch):
    fake = FakeStore({1: 20_000, 2: 1_000})

    async def lock_balance(conn, guild_id, user_id):
        lock = conn.db.wallet_locks[user_id]
        await lock.acquire()
        conn.held.append(lock)
        await asyncio.sleep(0)
        return conn.db.balances.get(user_id, 0)

    async def adjust(conn, *, guild_id, user_id, amount, reason):
        d = conn.db
        d.balances[user_id] = d.balances.get(user_id, 0) + amount
        d.ledger.append((user_id, amount, reason))
        conn.undo.append(lambda: (d.balances.__setitem__(user_id, d.balances[user_id] - amount), d.ledger.pop()))
        return d.balances[user_id]

    async def insert_request(conn, guild_id, user_id, kind, content, amount, expires_at):
        rid = len(conn.db.requests) + 1
        conn.db.requests[rid] = {
            "id": rid, "guild_id": guild_id, "user_id": user_id, "kind": kind, "content": dict(content),
            "amount": amount, "status": "pending", "created_at": NOW, "expires_at": expires_at,
            "staff_channel_id": None, "staff_message_id": None,
        }  # fmt: skip
        conn.undo.append(lambda: conn.db.requests.pop(rid))
        return rid

    async def lock_request(conn, request_id):
        lock = conn.db.request_locks[request_id]
        await lock.acquire()
        conn.held.append(lock)
        await asyncio.sleep(0)
        row = conn.db.requests.get(request_id)
        return requests.Request.from_row(row) if row else None

    async def set_status(conn, request_id, status, moderator_id, reason):
        row = conn.db.requests[request_id]
        before = row["status"]
        row["status"] = status
        conn.undo.append(lambda: row.__setitem__("status", before))

    async def pending(conn, guild_id, user_id, kind):
        return any(
            r["user_id"] == user_id and r["kind"] == kind and r["status"] == "pending"
            for r in conn.db.requests.values()
        )

    async def weekly(conn, guild_id, user_id, since):
        return sum(
            1
            for r in conn.db.requests.values()
            if r["user_id"] == user_id and r["kind"] == "feature" and r["status"] in ("pending", "accepted")
            and r["created_at"] >= since
        )  # fmt: skip

    async def due(guild_id, now):
        return [r["id"] for r in fake.requests.values() if r["status"] == "pending" and r["expires_at"] <= now]

    async def season_open(guild_id):
        return fake.season_open

    async def insert_item(conn, guild_id, user_id, item, gifted_by):
        if item.key in conn.db.inventory[user_id]:
            return False
        conn.db.inventory[user_id].add(item.key)
        return True

    async def save_title(conn, guild_id, user_id, text):
        conn.db.titles[user_id] = text

    monkeypatch.setattr(service, "_transaction", lambda: fake.transaction())
    monkeypatch.setattr(service, "_lock_balance", lock_balance)
    monkeypatch.setattr(service, "_season_open", season_open)
    monkeypatch.setattr(service, "_insert_item", insert_item)
    monkeypatch.setattr(service.currency_service, "adjust", adjust)
    fakes = {"_insert_request": insert_request, "_lock_request": lock_request, "_set_status": set_status,
             "_pending": pending, "_weekly": weekly, "_due": due, "_save_title": save_title}  # fmt: skip
    for name, fn in fakes.items():
        monkeypatch.setattr(requests, name, fn)
    return fake


TITLE = {"texte": "Le Roi"}
FEATURE = {"titre": "Ma vidéo", "lien": "", "texte": "", "image": ""}


async def test_submit_debits_and_records(store):
    out = await requests.submit(1, 1, "title", TITLE, now=NOW)
    assert out.ok and out.balance == 12_000
    assert store.ledger == [(1, -8000, f"shop_hold:{out.request.id}")]
    assert out.request.status == "pending" and out.request.expires_at == NOW + dt.timedelta(hours=48)


async def test_submit_refusals(store):
    store.season_open = False
    assert (await requests.submit(1, 1, "title", TITLE, now=NOW)).reason == "closed"
    store.season_open = True
    assert (await requests.submit(1, 2, "title", TITLE, now=NOW)).reason == "funds"
    assert store.balances[2] == 1_000 and store.ledger == []
    assert (await requests.submit(1, 1, "title", TITLE, now=NOW)).ok
    assert (await requests.submit(1, 1, "title", TITLE, now=NOW)).reason == "pending"
    first = await requests.submit(1, 1, "feature", FEATURE, now=NOW)
    await requests.refuse(first.request.id, 99, "hors sujet")  # a refused one does not count
    assert (await requests.submit(1, 1, "feature", FEATURE, now=NOW)).ok
    assert (await requests.submit(1, 1, "feature", FEATURE, now=NOW)).reason in ("pending", "weekly")


async def test_feature_is_weekly_once_accepted(store):
    first = await requests.submit(1, 1, "feature", FEATURE, now=NOW)
    await requests.accept(first.request.id, 99, AsyncMock())
    assert (await requests.submit(1, 1, "feature", FEATURE, now=NOW)).reason == "weekly"
    next_week = NOW + dt.timedelta(days=7)
    assert (await requests.submit(1, 1, "feature", FEATURE, now=next_week)).ok


async def test_accept_delivers_once_under_a_double_click(store):
    rid = (await requests.submit(1, 1, "title", TITLE, now=NOW)).request.id
    deliver = AsyncMock()
    a, b = await asyncio.gather(requests.accept(rid, 98, deliver), requests.accept(rid, 99, deliver))
    assert sorted((a.reason, b.reason)) == ["decided", "ok"]
    deliver.assert_awaited_once()
    assert store.requests[rid]["status"] == "accepted"


async def test_accept_and_refuse_race(store):
    rid = (await requests.submit(1, 1, "title", TITLE, now=NOW)).request.id
    a, b = await asyncio.gather(requests.accept(rid, 98, AsyncMock()), requests.refuse(rid, 99, "non"))
    assert sorted((a.reason, b.reason)) == ["decided", "ok"]
    refunded = any(reason.startswith("shop_refund:request:") for _, _, reason in store.ledger)
    assert refunded == (store.requests[rid]["status"] == "refused")


async def test_failed_delivery_keeps_it_pending(store):
    rid = (await requests.submit(1, 1, "title", TITLE, now=NOW)).request.id
    out = await requests.accept(rid, 99, AsyncMock(side_effect=RuntimeError("Discord refuse")))
    assert (out.ok, out.reason, out.detail) == (False, "delivery", "Discord refuse")
    assert store.requests[rid]["status"] == "pending" and store.balances[1] == 12_000


async def test_refuse_refunds(store):
    rid = (await requests.submit(1, 1, "role", {"nom": "Roi", "couleur": "#ff0000"}, now=NOW)).request.id
    out = await requests.refuse(rid, 99, "nom déplacé")
    assert out.ok and out.request.amount == 15_000
    assert store.balances[1] == 20_000 and store.ledger[-1] == (1, 15_000, f"shop_refund:request:{rid}")
    assert (await requests.refuse(rid, 99, "encore")).reason == "decided"


async def test_expire_due_refunds_only_old_pending(store):
    old = (await requests.submit(1, 1, "title", TITLE, now=NOW)).request.id
    fresh = (await requests.submit(1, 1, "feature", FEATURE, now=NOW + dt.timedelta(hours=47))).request.id
    expired = await requests.expire_due(1, now=NOW + dt.timedelta(hours=48, minutes=1))
    assert [r.id for r in expired] == [old]
    assert store.requests[old]["status"] == "expired" and store.requests[fresh]["status"] == "pending"
    assert store.ledger[-1] == (1, 8000, f"shop_refund:request:{old}")
    assert await requests.expire_due(1, now=NOW + dt.timedelta(hours=49)) == []


async def test_store_title_grants_the_item_once(store):
    async with store.transaction() as conn:
        await requests.store_title(conn, 1, 1, "Le Roi")
        await requests.store_title(conn, 1, 1, "La Reine")
    assert store.titles[1] == "La Reine" and store.inventory[1] == {catalog.CUSTOM_TITLE}


# --- final review fixes -----------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["👑🔥👑", "Roi 👑"])
def test_a_title_with_emoji_is_refused(text):
    with pytest.raises(requests.RequestError) as err:
        requests.clean("title", {"texte": text})
    assert err.value.reason == "emoji"


def test_showcase_title_price_ignores_the_custom_title():
    from bot.cogs.shop import showcase

    assert showcase._prices("titre") == showcase._prices("titre").split(" / ")[0].removesuffix(" pièces") + " pièces"
    assert "8" not in showcase._prices("titre")


def test_gifting_a_look_skips_the_custom_title():
    trial = ProfileStyle(title=catalog.CUSTOM_TITLE, frame="frame:neon", custom_title="Le Roi")
    assert fitting.gift_keys(trial, {}) == ["frame:neon"]

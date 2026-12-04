import datetime as dt
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.loldle import collection
from bot.cogs.loldle.collection import Entry

# The collection is one idempotent upsert built from loldle_results; there is no database in the
# test suite, so these pin the statement's shape (its syntax is checked with pglast).


def _sql():
    return " ".join(collection.SYNC_SQL.split())


def test_win_adds_the_champion_once():
    sql = _sql()
    assert "GROUP BY r.guild_id, r.user_id, d.champion_id" in sql
    assert "ON CONFLICT (guild_id, user_id, champion_id) DO UPDATE" in sql
    assert "first_day = LEAST(loldle_collection.first_day, EXCLUDED.first_day)" in sql


def test_gold_is_kept_once_earned():
    sql = _sql()
    assert "BOOL_OR(r.tries <= 3)" in sql
    assert "gold = loldle_collection.gold OR EXCLUDED.gold" in sql


def test_wins_before_launch_are_ignored():
    sql = _sql()
    assert "s.number = 1" in sql and "r.solved_at >= s.started_at" in sql


async def test_sync_runs_for_the_guild():
    pool = MagicMock()
    pool.execute = AsyncMock(return_value="INSERT 0 3")
    with patch.object(collection, "get_pool", return_value=pool):
        assert await collection.sync(7) == 3
    assert pool.execute.await_args.args[1] == 7


def test_collection_text_counts_and_pages():
    entries = [Entry(f"C{i}", dt.date(2027, 1, 1), gold=i < 12) for i in range(47)]
    text, pages = collection.collection_text(entries, total=170, page=0, names={})
    assert "47 / 170 champions · 12 en or" in text and pages == 2
    assert "⭐ C0" in text and "C46" not in text
    assert "C46" in collection.collection_text(entries, total=170, page=1, names={})[0]


def _session(status=200, body=b"jpeg", exc=None):
    resp = MagicMock(status=status)
    resp.read = AsyncMock(return_value=body)
    ctx = MagicMock(__aenter__=AsyncMock(return_value=resp), __aexit__=AsyncMock(return_value=False))
    session = MagicMock()
    session.get = MagicMock(side_effect=exc) if exc else MagicMock(return_value=ctx)
    return session


async def test_splash_cache_hits_disk_second_time(tmp_path):
    session = _session()
    assert await collection.splash("Ahri", session, root=tmp_path) == b"jpeg"
    assert await collection.splash("Ahri", session, root=tmp_path) == b"jpeg"
    assert session.get.call_count == 1
    assert (tmp_path / "Ahri.jpg").read_bytes() == b"jpeg"


async def test_splash_download_failure_returns_none(tmp_path):
    import aiohttp

    assert await collection.splash("Ahri", _session(status=404), root=tmp_path) is None
    assert await collection.splash("Ahri", _session(exc=aiohttp.ClientError()), root=tmp_path) is None
    assert not (tmp_path / "Ahri.jpg").exists()


@pytest.mark.parametrize("bad", ["../../etc/passwd", "NotAChampion", ""])
async def test_splash_only_for_known_champions(tmp_path, bad):
    session = _session()
    assert await collection.splash(bad, session, root=tmp_path) is None
    session.get.assert_not_called()


async def test_cog_syncs_the_collection_on_a_win_and_never_raises():
    from bot.cogs.loldle import cog as loldle_cog
    from bot.cogs.loldle.events import Event

    bot = MagicMock()
    bot.config.guild_id = 1
    bot.is_ready = MagicMock(return_value=False)
    c = loldle_cog.LoldleCog(bot)
    c._pay_wins = AsyncMock()
    event = MagicMock(spec=Event, guild_id=1, kind="win", user_id=2, day=dt.date(2027, 1, 1))
    with patch.object(loldle_cog.collection, "sync", AsyncMock(side_effect=RuntimeError)) as sync:
        await c._on_event(event)
    sync.assert_awaited_once_with(1)
    c._pay_wins.assert_awaited_once()


async def test_shop_loads_splashes_through_the_loldle_session():
    from bot.cogs.shop import cog as shop_cog

    bot = MagicMock()
    loldle = MagicMock(_session=object())
    bot.cogs = {"LoldleCog": loldle}
    c = shop_cog.ShopCog(bot)
    with patch.object(shop_cog.loldle_collection, "splash", AsyncMock(return_value=b"jpg")) as splash:
        assert await c.splash("Ahri") == b"jpg"
    assert splash.await_args.args == ("Ahri", loldle._session)
    bot.cogs = {}
    assert await c.splash("Ahri") is None

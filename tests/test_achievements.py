import asyncio
import datetime as dt
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.achievements import catalog, service
from bot.cogs.achievements.catalog import ACHIEVEMENTS, BY_KEY
from bot.cogs.loldle.rules import FULL_DAY_MINUTES, DayInfo


def test_catalogue_matches_the_design():
    assert len(ACHIEVEMENTS) == 25  # the design table: 23 rows, « Niveau 10 / 25 / 50 » is three
    assert len(BY_KEY) == 25
    assert {a.key for a in ACHIEVEMENTS if a.hidden} == {"couche_tard", "fidele"}
    assert sum(a.coins for a in ACHIEVEMENTS) == 16_700


@pytest.mark.parametrize("achievement", ACHIEVEMENTS, ids=lambda a: a.key)
def test_unlockable_thresholds(achievement):
    below = {achievement.metric: achievement.threshold - 1}
    at = {achievement.metric: achievement.threshold}
    assert achievement.key not in catalog.unlockable(below)
    assert achievement.key in catalog.unlockable(at)
    assert achievement.key not in catalog.unlockable(at, unlocked={achievement.key})


def test_hidden_achievements_show_question_marks():
    text = catalog.progress_text({"bavard", "premiers_mots"})
    assert "2 / 25 débloqués" in text
    assert "✅ **Bavard**" in text
    assert "??? " in text and "Couche-tard" not in text
    assert "Couche-tard" in catalog.progress_text({"couche_tard"})


def test_best_streak_counts_frozen_and_excused_days():
    d = [dt.date(2027, 1, i) for i in range(1, 11)]
    days = [DayInfo(x, FULL_DAY_MINUTES) for x in d]
    days[3] = DayInfo(d[3], 10)  # bot down on the 4th: excused
    solved = {d[0], d[1], d[2], d[4], d[5], d[7]}
    assert service.best_streak(days, solved) == 5  # 1,2,3,(4 excused),5,6 then 7 breaks
    assert service.best_streak([], set()) == 0


def test_metrics_ignore_activity_before_launch():
    for name, sql in service.QUERIES.items():
        assert "$2" in sql, name  # every metric is bounded by the season 1 launch


def test_voice_sessions_are_capped_at_twelve_hours():
    sql = " ".join(service.QUERIES["voice_hours"].split())
    assert "started_at + INTERVAL '12 hours'" in sql and "GREATEST(started_at, $2)" in sql


async def test_metrics_empty_before_launch():
    with patch.object(service, "_launch", AsyncMock(return_value=None)):
        assert await service.metrics(1, [2]) == {}


@pytest.fixture
def ledger(monkeypatch):
    state = {"rows": set(), "paid": []}

    @asynccontextmanager
    async def tx():
        yield MagicMock()

    async def insert(conn, guild_id, user_id, key):
        await asyncio.sleep(0)  # let the other unlock interleave
        if (user_id, key) in state["rows"]:
            return False
        state["rows"].add((user_id, key))
        return True

    async def adjust(conn, *, guild_id, user_id, amount, reason):
        state["paid"].append((user_id, amount, reason))

    monkeypatch.setattr(service, "_transaction", tx)
    monkeypatch.setattr(service, "_lock_balance", AsyncMock(return_value=0))
    monkeypatch.setattr(service, "_insert", insert)
    monkeypatch.setattr(service.currency_service, "adjust", adjust)
    return state


async def test_unlock_pays_once_under_race(ledger):
    first, second = await asyncio.gather(service.unlock(1, 2, ["bavard"]), service.unlock(1, 2, ["bavard"]))
    assert len(first) + len(second) == 1
    assert ledger["paid"] == [(2, 500, "achievement:bavard")]


async def test_unknown_keys_are_ignored(ledger):
    assert await service.unlock(1, 2, ["nope"]) == []


async def test_event_hook_never_breaks_the_event():
    runner = AsyncMock(side_effect=RuntimeError("boom"))
    service.set_runner(runner)
    try:
        service.poke(1, 2, 3)  # returns at once, the check runs in the background
        await asyncio.sleep(0)
        await asyncio.gather(*list(service._tasks), return_exceptions=True)
    finally:
        service.set_runner(None)
    assert runner.await_count == 2
    service.poke(1, 2)  # no runner (cog not loaded): nothing happens


async def test_cog_announces_unlocks_in_private():
    from bot.cogs.achievements import cog as ach_cog

    bot = MagicMock()
    user = MagicMock()
    user.send = AsyncMock()
    bot.get_user = MagicMock(return_value=user)
    c = ach_cog.AchievementsCog(bot)
    with patch.object(ach_cog.service, "check", AsyncMock(return_value=[BY_KEY["bavard"]])):
        await c.check_and_announce(1, 2)
    assert user.send.await_args.args[0] == "🏆 Succès débloqué : **Bavard** (+500 🪙)"


async def test_badge_labels_from_achievements_and_seasons():
    from bot.cogs.achievements import cog as ach_cog

    c = ach_cog.AchievementsCog(MagicMock())
    labels = await c.badge_labels(1, ["achievement:bavard", "season:1", "achievement:nope"])
    assert labels == ["Bavard", "Saison 1"]


# --- hooks in the other cogs ---------------------------------------------------------------------


async def test_paying_message_counts_a_message_minute():
    from bot.cogs.levels import service as levels_service

    conn = MagicMock()
    conn.fetchval = AsyncMock(return_value=True)
    await levels_service.mark_message_xp(conn, 1, 2)
    sql = " ".join(conn.fetchval.await_args.args[0].split())
    assert "message_minutes = x.message_minutes + 1" in sql and "VALUES ($1, $2, NOW(), 1)" in sql


def test_poke_skips_the_house():
    runner = AsyncMock()
    service.set_runner(runner)
    try:
        with patch.object(service.asyncio, "get_running_loop") as loop:
            service.poke(1, service.currency_service.HOUSE_USER_ID)
        loop.return_value.create_task.assert_not_called()
    finally:
        service.set_runner(None)


async def test_shop_purchase_and_gift_poke_the_buyer(monkeypatch):
    from bot.cogs.shop import service as shop_service

    pokes = []
    monkeypatch.setattr(shop_service.achievements, "poke", lambda g, *u: pokes.append((g, u)))

    @asynccontextmanager
    async def tx():
        yield MagicMock()

    monkeypatch.setattr(shop_service, "_transaction", tx)
    monkeypatch.setattr(shop_service, "_season_open", AsyncMock(return_value=True))
    monkeypatch.setattr(shop_service, "_lock_balance", AsyncMock(return_value=10_000))
    monkeypatch.setattr(shop_service, "_owned_rows", AsyncMock(return_value={}))
    monkeypatch.setattr(shop_service, "_insert_item", AsyncMock(return_value=True))
    monkeypatch.setattr(shop_service, "_gifted_today", AsyncMock(return_value=0))
    monkeypatch.setattr(shop_service.currency_service, "adjust", AsyncMock(return_value=9_000))
    assert (await shop_service.checkout(1, 2, ["title:stratege"])).ok
    assert (await shop_service.give(1, 2, 3, 500)).ok
    assert pokes == [(1, (2,)), (1, (2,))]


async def test_loldle_win_pokes_the_winner():
    from bot.cogs.loldle import cog as loldle_cog
    from bot.cogs.loldle.events import Event

    bot = MagicMock()
    bot.config.guild_id = 1
    bot.is_ready = MagicMock(return_value=False)
    c = loldle_cog.LoldleCog(bot)
    c._pay_wins = AsyncMock()
    event = MagicMock(spec=Event, guild_id=1, kind="win", user_id=2, day=dt.date(2027, 1, 1))
    with (
        patch.object(loldle_cog.collection, "sync", AsyncMock()),
        patch.object(loldle_cog.achievements, "poke") as poke,
    ):
        await c._on_event(event)
    poke.assert_called_once_with(1, 2)

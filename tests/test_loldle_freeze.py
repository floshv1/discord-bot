import datetime as dt
from unittest.mock import AsyncMock, MagicMock, patch

from bot.cogs.loldle import freezes, rewards, rules
from bot.cogs.shop import catalog

D = dt.date(2027, 3, 10)
FULL = rules.FULL_DAY_MINUTES


def _days(*days, up=FULL):
    return [rules.DayInfo(d, up) for d in days]


def _back(n):
    return D - dt.timedelta(days=n)


def test_freeze_saves_a_streak_on_a_full_day_without_a_win():
    days = _days(_back(3), _back(2), _back(1))
    assert freezes.streak_to_save(days, {_back(3), _back(2)}, _back(1)) == 2


def test_freeze_not_used_on_a_won_day_or_without_a_streak():
    days = _days(_back(3), _back(2), _back(1))
    assert freezes.streak_to_save(days, {_back(2), _back(1)}, _back(1)) == 0  # won yesterday
    assert freezes.streak_to_save(days, set(), _back(1)) == 0  # nothing to save
    assert freezes.streak_to_save(days, {_back(3)}, _back(1)) == 0  # streak already broken the day before


def test_freeze_not_used_when_the_bot_was_down():
    days = _days(_back(2)) + _days(_back(1), up=10)  # yesterday excused anyway
    assert freezes.streak_to_save(days, {_back(2)}, _back(1)) == 0


def test_frozen_day_keeps_the_streak_but_pays_nothing():
    won, frozen = {_back(3), _back(2)}, {_back(1)}
    days = _days(_back(3), _back(2), _back(1), D)
    assert rules.streak(days, won | frozen, D) == 3  # today not won yet: the run is still alive
    # The streak bonus of today's win counts the frozen day…
    assert rewards.streak_before(won | frozen | {D}, D) == 3
    # …but the frozen day itself is no result, so the sweep (which pays results) never pays it.
    assert rewards.reward(4, 3) == 100 + 30


def test_freeze_reserve_is_capped():
    assert catalog.BY_KEY["streak_freeze"].max_stack == 3


async def test_freeze_used_once_for_a_missed_day():
    conn = MagicMock()
    conn.fetchval = AsyncMock(side_effect=[1, None])  # inserted the first time, conflict the second
    tx = MagicMock(__aenter__=AsyncMock(return_value=None), __aexit__=AsyncMock(return_value=False))
    conn.transaction = MagicMock(return_value=tx)
    pool = MagicMock()
    pool.acquire = MagicMock(
        return_value=MagicMock(__aenter__=AsyncMock(return_value=conn), __aexit__=AsyncMock(return_value=False))
    )
    days = _days(_back(3), _back(2), _back(1))
    with (
        patch.object(freezes, "get_pool", return_value=pool),
        patch.object(freezes, "_holders", AsyncMock(return_value={7: 2})),
        patch.object(freezes.service, "all_days", AsyncMock(return_value=days)),
        patch.object(freezes.service, "solved_days", AsyncMock(return_value={_back(3), _back(2)})),
        patch.object(freezes.shop_service, "consume", AsyncMock(return_value=True)) as consume,
    ):
        first = await freezes.apply(1, _back(1))
        second = await freezes.apply(1, _back(1))
    assert first == [(7, 2, 1)]
    assert second == []
    assert consume.await_count == 1


async def test_cog_spends_freezes_once_a_day_and_tells_the_member():
    from bot.cogs.loldle import cog as loldle_cog

    bot = MagicMock()
    member = MagicMock()
    member.send = AsyncMock()
    bot.get_user = MagicMock(return_value=member)
    c = loldle_cog.LoldleCog(bot)
    with patch.object(loldle_cog.freezes, "apply", AsyncMock(return_value=[(7, 12, 1)])) as apply:
        await c._spend_freezes(1, D)
        await c._spend_freezes(1, D)
    apply.assert_awaited_once_with(1, D - dt.timedelta(days=1))
    text = member.send.await_args.args[0]
    assert "12 jours" in text and "Il t'en reste 1" in text

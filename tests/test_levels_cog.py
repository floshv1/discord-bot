import datetime as dt
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.cogs.levels import cog as levels_cog
from bot.cogs.levels.service import XpChange

SEASON = {"id": 1, "number": 1, "started_at": dt.datetime(2027, 1, 1, tzinfo=dt.UTC)}
CONFIG = {
    "announce_channel_id": 70,
    "excluded_channel_ids": [99],
    "role_ids": '{"10": 1010, "20": 1020}',
    "private": False,
}


def _pool():
    conn = AsyncMock()
    conn.transaction = MagicMock(
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=None), __aexit__=AsyncMock(return_value=False))
    )
    pool = MagicMock()
    pool.acquire = MagicMock(
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=conn), __aexit__=AsyncMock(return_value=False))
    )
    return pool, conn


def _cog():
    bot = MagicMock()
    bot.config.guild_id = 1
    c = levels_cog.LevelsCog(bot)
    c._season, c._config = SEASON, CONFIG
    c.apply = AsyncMock()
    return c


def _message(content="salut tout le monde", channel_id=5, attachments=(), bot=False, guild_id=1):
    m = MagicMock()
    m.content, m.attachments = content, list(attachments)
    m.author.bot, m.author.id = bot, 42
    m.guild.id = guild_id
    m.channel.id = channel_id
    return m


async def _send(cog, message, claimed=True):
    pool, _ = _pool()
    change = XpChange(42, 0, 0, 0, 0)
    with (
        patch.object(levels_cog, "get_pool", return_value=pool),
        patch.object(levels_cog.service, "mark_message_xp", AsyncMock(return_value=claimed)),
        patch.object(levels_cog.service, "add_xp", AsyncMock(return_value=change)) as add,
    ):
        await cog.on_message(message)
    return add


@pytest.mark.asyncio
async def test_a_real_message_gives_twenty_xp():
    add = await _send(_cog(), _message())
    assert add.await_args.args[1:] == (1, 42, 20)


@pytest.mark.asyncio
async def test_short_message_gives_nothing():
    add = await _send(_cog(), _message(content="ok"))
    add.assert_not_awaited()


@pytest.mark.asyncio
async def test_excluded_channel_gives_nothing():
    add = await _send(_cog(), _message(channel_id=99))
    add.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_active_season_gives_nothing():
    cog = _cog()
    cog._season = None
    add = await _send(cog, _message())
    add.assert_not_awaited()


@pytest.mark.asyncio
async def test_second_message_within_a_minute_gives_nothing():
    cog = _cog()
    await _send(cog, _message())
    add = await _send(cog, _message())  # the in-memory cooldown stops it before the database
    add.assert_not_awaited()


@pytest.mark.asyncio
async def test_cooldown_claimed_in_database_gives_nothing():
    add = await _send(_cog(), _message(), claimed=False)  # e.g. paid just before a restart
    add.assert_not_awaited()


def _member(uid, bot=False, self_deaf=False):
    m = MagicMock()
    m.id, m.bot = uid, bot
    m.voice = SimpleNamespace(deaf=False, self_deaf=self_deaf)
    return m


def _guild(*channels, afk=None):
    g = MagicMock()
    g.id = 1
    g.voice_channels = list(channels)
    g.afk_channel = afk
    return g


def _channel(*members):
    c = MagicMock()
    c.members = list(members)
    return c


async def _voice_pass(cog, guild, minute_index):
    pool, _ = _pool()
    with (
        patch.object(levels_cog, "get_pool", return_value=pool),
        patch.object(levels_cog.service, "voice_minute", AsyncMock(return_value=minute_index)),
        patch.object(levels_cog.service, "add_xp", AsyncMock(return_value=XpChange(42, 0, 0, 0, 0))) as add,
    ):
        await cog.voice_pass(guild)
    return add


@pytest.mark.asyncio
async def test_voice_needs_two_listeners():
    add = await _voice_pass(_cog(), _guild(_channel(_member(1), _member(2, bot=True))), 0)
    add.assert_not_awaited()


@pytest.mark.asyncio
async def test_voice_pays_each_listener():
    add = await _voice_pass(_cog(), _guild(_channel(_member(1), _member(2), _member(3, self_deaf=True))), 0)
    assert sorted(c.args[2] for c in add.await_args_list) == [1, 2]


@pytest.mark.asyncio
async def test_afk_channel_pays_nothing():
    afk = _channel(_member(1), _member(2))
    add = await _voice_pass(_cog(), _guild(afk, afk=afk), 0)
    add.assert_not_awaited()


@pytest.mark.asyncio
async def test_voice_minutes_survive_a_restart():
    guild = _guild(_channel(_member(1), _member(2)))
    add = await _voice_pass(_cog(), guild, 130)  # minute 130 already counted in the database: even → 1 XP
    assert all(c.args[3] == 1 for c in add.await_args_list) and add.await_count == 2
    add = await _voice_pass(_cog(), guild, 131)
    add.assert_not_awaited()


@pytest.mark.asyncio
async def test_one_broken_member_does_not_stop_the_pass():
    pool, _ = _pool()
    cog = _cog()
    guild = _guild(_channel(_member(1), _member(2)))
    with (
        patch.object(levels_cog, "get_pool", return_value=pool),
        patch.object(levels_cog.service, "voice_minute", AsyncMock(side_effect=[RuntimeError("boom"), 0])),
        patch.object(levels_cog.service, "add_xp", AsyncMock(return_value=XpChange(2, 0, 0, 0, 0))) as add,
    ):
        await cog.voice_pass(guild)
    assert add.await_count == 1


# --- apply: rewards, roles, announcements ---------------------------------------------------


def _apply_cog():
    bot = MagicMock()
    bot.config.guild_id = 1
    c = levels_cog.LevelsCog(bot)
    c._season, c._config = SEASON, CONFIG
    return c


def _apply_guild(roles=()):
    g = MagicMock()
    g.id = 1
    member = MagicMock()
    member.id, member.display_name = 42, "Flosh"
    member.roles = list(roles)
    member.add_roles, member.remove_roles, member.send = AsyncMock(), AsyncMock(), AsyncMock()
    member.color = discord.Color.default()
    g.get_member.return_value = member
    g.get_role.side_effect = lambda rid: SimpleNamespace(id=rid, name=f"Niveau {rid - 1000}")
    channel = MagicMock()
    channel.send = AsyncMock()
    g.get_channel.return_value = channel
    return g, member, channel


async def _apply(cog, guild, change, paid=False, paid_levels=None, lock=None, live_season=1):
    pool, conn = _pool()
    conn.fetchrow = AsyncMock(return_value={"number": live_season} if live_season else None)
    if paid_levels is None:
        paid_levels = set(range(1, change.new_season + 1)) if paid else set(range(1, change.old_season + 1))
    with (
        patch.object(levels_cog, "get_pool", return_value=pool),
        patch.object(levels_cog.service, "paid_levels", AsyncMock(return_value=paid_levels)),
        patch.object(levels_cog.currency, "get_balance_locked", lock or AsyncMock(return_value=0)),
        patch.object(levels_cog.currency, "adjust", AsyncMock(return_value=0)) as adjust,
        patch.object(levels_cog, "mark_coins_dirty"),
        patch.object(levels_cog.LevelsCog, "_avatar", AsyncMock(return_value=None)),
    ):
        await cog.apply(guild, change)
    return adjust


@pytest.mark.asyncio
async def test_jumping_three_levels_pays_each_once():
    g, _, _ = _apply_guild()
    adjust = await _apply(_apply_cog(), g, XpChange(42, 4, 7, 4, 7))
    assert [(c.kwargs["amount"], c.kwargs["reason"]) for c in adjust.await_args_list] == [
        (100, "level_reward:1:5"),
        (120, "level_reward:1:6"),
        (140, "level_reward:1:7"),
    ]
    adjust = await _apply(_apply_cog(), g, XpChange(42, 4, 7, 4, 7), paid=True)
    adjust.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_level_change_does_nothing():
    g, _, channel = _apply_guild()
    adjust = await _apply(_apply_cog(), g, XpChange(42, 3, 3, 3, 3))
    adjust.assert_not_awaited()
    channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_role_tier_change_swaps_roles():
    old = SimpleNamespace(id=1020, name="Niveau 20")
    g, member, _ = _apply_guild(roles=[old])
    await _apply(_apply_cog(), g, XpChange(42, 9, 11, 9, 11))
    assert member.add_roles.await_args.args[0].id == 1010
    assert member.remove_roles.await_args.args[0] is old


@pytest.mark.asyncio
async def test_forbidden_role_does_not_stop_the_loop():
    g, member, channel = _apply_guild()
    member.add_roles.side_effect = discord.Forbidden(MagicMock(status=403), "Missing Permissions")
    await _apply(_apply_cog(), g, XpChange(42, 9, 10, 9, 10))
    channel.send.assert_awaited()


@pytest.mark.asyncio
async def test_tier_announcement_is_an_image():
    g, _, channel = _apply_guild()
    await _apply(_apply_cog(), g, XpChange(42, 9, 10, 9, 10))
    assert isinstance(channel.send.await_args.kwargs["file"], discord.File)


@pytest.mark.asyncio
async def test_plain_announcement_is_one_line():
    g, _, channel = _apply_guild()
    await _apply(_apply_cog(), g, XpChange(42, 4, 5, 4, 5))
    text = channel.send.await_args.args[0]
    assert "\n" not in text and "niveau 5" in text and "100" in text
    assert "file" not in channel.send.await_args.kwargs


@pytest.mark.asyncio
async def test_private_mode_sends_a_dm():
    cog = _apply_cog()
    cog._config = {**CONFIG, "private": True}
    g, member, channel = _apply_guild()
    await _apply(cog, g, XpChange(42, 4, 5, 4, 5))
    member.send.assert_awaited()
    channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_levels_lost_by_a_crash_are_paid_at_the_next_level_up():
    g, _, _ = _apply_guild()
    adjust = await _apply(_apply_cog(), g, XpChange(42, 4, 5, 4, 5), paid_levels={1, 2})
    assert [c.kwargs["reason"] for c in adjust.await_args_list] == [
        "level_reward:1:3",
        "level_reward:1:4",
        "level_reward:1:5",
    ]


@pytest.mark.asyncio
async def test_wallet_is_locked_before_reading_what_was_paid():
    order = []
    lock = AsyncMock(side_effect=lambda *a, **k: order.append("lock"))
    g, _, _ = _apply_guild()
    cog = _apply_cog()
    pool, conn = _pool()
    conn.fetchrow = AsyncMock(return_value={"number": 1})
    with (
        patch.object(levels_cog, "get_pool", return_value=pool),
        patch.object(
            levels_cog.service, "paid_levels", AsyncMock(side_effect=lambda *a: order.append("paid") or set())
        ),
        patch.object(levels_cog.currency, "get_balance_locked", lock),
        patch.object(levels_cog.currency, "adjust", AsyncMock(return_value=0)),
        patch.object(levels_cog, "mark_coins_dirty"),
        patch.object(levels_cog.LevelsCog, "_avatar", AsyncMock(return_value=None)),
    ):
        await cog.apply(g, XpChange(42, 4, 5, 4, 5))
    assert order[:2] == ["lock", "paid"]


@pytest.mark.asyncio
async def test_losing_a_tier_is_not_announced_as_a_level_up():
    new = SimpleNamespace(id=1010, name="Niveau 10")
    old = SimpleNamespace(id=1020, name="Niveau 20")
    g, member, channel = _apply_guild(roles=[old])
    await _apply(_apply_cog(), g, XpChange(42, 0, 0, 25, 15))
    channel.send.assert_not_awaited()
    assert member.add_roles.await_args.args[0].id == new.id
    assert member.remove_roles.await_args.args[0] is old


@pytest.mark.asyncio
async def test_messages_check_achievements_at_most_every_ten_minutes():
    cog = _cog()
    clock = [1000.0]
    with (
        patch.object(levels_cog.time, "monotonic", side_effect=lambda: clock[0]),
        patch.object(levels_cog.achievements, "poke") as poke,
    ):
        await _send(cog, _message())
        clock[0] += 61  # next paying minute: XP, but no new check
        await _send(cog, _message())
        clock[0] += levels_cog.ACHIEVEMENT_CHECK_EVERY
        await _send(cog, _message())
    assert poke.call_count == 2


# --- lot 1 minors, fixed 06/12 ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_thread_of_an_excluded_channel_gives_nothing():
    message = _message(channel_id=500)
    message.channel.parent_id = 99
    add = await _send(_cog(), message)
    add.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_tier_role_is_given_back_at_the_next_level():
    # Tier 10 reached earlier but the role was refused (hierarchy): a later level-up retries it.
    g, member, channel = _apply_guild(roles=[])
    await _apply(_apply_cog(), g, XpChange(42, 11, 12, 11, 12))
    assert member.add_roles.await_args.args[0].id == 1010
    assert "file" not in channel.send.await_args.kwargs  # no second tier announcement


@pytest.mark.asyncio
async def test_member_with_the_right_role_is_left_alone():
    g, member, _ = _apply_guild(roles=[SimpleNamespace(id=1010, name="Niveau 10")])
    await _apply(_apply_cog(), g, XpChange(42, 11, 12, 11, 12))
    member.add_roles.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["season_launch", "season_finish"])
async def test_season_command_error_is_reported(name):
    c = levels_cog.LevelsCog(MagicMock())
    c._confirm = AsyncMock(return_value=True)
    c.refresh = AsyncMock()
    i = MagicMock()
    i.guild_id = 1
    i.edit_original_response = AsyncMock()
    boom = AsyncMock(side_effect=RuntimeError("db down"))
    with (
        patch.object(levels_cog.seasons, "launch", boom),
        patch.object(levels_cog.seasons, "finish", boom),
        patch.object(levels_cog.seasons, "open_markets", AsyncMock(return_value=[])),
    ):
        await getattr(c, name).callback(c, i)
    assert "❌" in i.edit_original_response.await_args.kwargs["content"]


@pytest.mark.asyncio
async def test_level_up_computed_before_a_season_change_is_not_paid():
    # `terminer` ran between the XP and the payout: the cached season 1 is over, nothing is paid.
    g, _, _ = _apply_guild()
    adjust = await _apply(_apply_cog(), g, XpChange(42, 4, 5, 4, 5), live_season=2)
    adjust.assert_not_awaited()

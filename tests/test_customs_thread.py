"""The players' private thread: who is in it, what it receives, and what happens without it."""

import datetime as dt
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.cogs.customs import cog as customs_cog

SLOT = dt.datetime(2027, 1, 1, 20, tzinfo=dt.UTC)


def _http(kind, status):
    return kind(MagicMock(status=status, reason="x"), "x")


def _custom(**kw):
    return {
        "id": 5, "guild_id": 10, "organiser_id": 1, "channel_id": 20, "message_id": 30, "mode": "fixed",
        "start_at": SLOT, "status": "signup", "thread_id": None, "thread_members": [],
    } | kw  # fmt: skip


@pytest.fixture
def world():
    """A cog, its channel and thread, and the two rows sync_thread reads and writes."""
    thread = MagicMock(id=77, archived=False)
    thread.send, thread.add_user, thread.remove_user, thread.edit = (AsyncMock() for _ in range(4))
    channel = MagicMock(id=20)
    channel.create_thread, channel.send = AsyncMock(return_value=thread), AsyncMock()
    bot = MagicMock()
    bot.get_channel.side_effect = {20: channel, 77: thread}.get
    bot.fetch_channel = AsyncMock(side_effect=_http(discord.NotFound, 404))
    w = SimpleNamespace(cog=customs_cog.CustomsCog(bot), bot=bot, channel=channel, thread=thread)
    w.custom, w.rows = (
        _custom(),
        [{"id": 1, "user_id": 101, "person_id": 1}, {"id": 2, "user_id": None, "person_id": 2}],
    )

    async def save(cid, thread_id, members):
        w.custom |= {"thread_id": thread_id, "thread_members": members}

    with (
        patch.object(customs_cog.service, "get", AsyncMock(side_effect=lambda cid: dict(w.custom))),
        patch.object(customs_cog.service, "signups", AsyncMock(side_effect=lambda cid: list(w.rows))),
        patch.object(customs_cog.service, "set_thread", AsyncMock(side_effect=save)),
    ):
        yield w


def _ids(mock):
    return [c.args[0].id for c in mock.await_args_list]


async def test_the_first_signup_opens_a_private_thread_for_the_players(world):
    await world.cog.sync_thread(5)
    kw = world.channel.create_thread.await_args.kwargs
    assert kw["type"] is discord.ChannelType.private_thread and "21h" in kw["name"]
    assert sorted(_ids(world.thread.add_user)) == [1, 101]  # the organiser runs the evening; the guest has no account
    assert "/10/20/30" in world.thread.send.await_args.args[0]  # the way back to the card


async def test_nobody_signed_up_no_thread(world):
    world.rows = [world.rows[1]]
    await world.cog.sync_thread(5)
    world.channel.create_thread.assert_not_awaited()


async def test_only_the_changes_are_sent(world):
    await world.cog.sync_thread(5)
    world.thread.add_user.reset_mock()
    await world.cog.sync_thread(5)
    world.thread.add_user.assert_not_awaited()  # someone who left the thread is not dragged back
    world.rows = [{"id": 3, "user_id": 103, "person_id": 3}]
    await world.cog.sync_thread(5)
    assert _ids(world.thread.add_user) == [103] and _ids(world.thread.remove_user) == [101]
    world.channel.create_thread.assert_awaited_once()


async def test_a_member_who_cannot_be_added_does_not_block_the_others(world):
    world.rows.append({"id": 3, "user_id": 103, "person_id": 3})
    world.thread.add_user.side_effect = lambda m: (
        (_ for _ in ()).throw(_http(discord.NotFound, 404)) if m.id == 1 else None
    )
    await world.cog.sync_thread(5)
    assert sorted(_ids(world.thread.add_user)) == [1, 101, 103]


async def test_without_the_permission_it_is_asked_once_and_the_custom_goes_on(world):
    world.channel.create_thread.side_effect = _http(discord.Forbidden, 403)
    await world.cog.sync_thread(5)
    await world.cog.sync_thread(5)
    world.channel.create_thread.assert_awaited_once()


async def test_a_thread_deleted_by_a_moderator_is_not_made_again(world):
    world.custom |= {"thread_id": 88, "thread_members": [1]}
    await world.cog.sync_thread(5)
    world.channel.create_thread.assert_not_awaited()


@pytest.mark.parametrize("status", ["done", "cancelled"])
async def test_the_end_archives_the_thread(world, status):
    world.custom |= {"thread_id": 77, "thread_members": [1, 101], "status": status}
    await world.cog.sync_thread(5)
    world.thread.edit.assert_awaited_once_with(archived=True)
    world.thread.remove_user.assert_not_awaited()


async def test_the_reminder_goes_to_the_thread(world):
    await world.cog._remind(_custom(thread_id=77))
    assert "<@101>" in world.thread.send.await_args.args[0]
    world.channel.send.assert_not_awaited()


@pytest.mark.parametrize("thread_id", [None, 88])
async def test_the_reminder_falls_back_to_the_channel(world, thread_id):
    await world.cog._remind(_custom(thread_id=thread_id))
    assert "<@101>" in world.channel.send.await_args.args[0]


async def test_the_reminder_falls_back_when_the_thread_refuses(world):
    world.thread.send.side_effect = _http(discord.Forbidden, 403)
    await world.cog._remind(_custom(thread_id=77))
    world.channel.send.assert_awaited_once()


async def test_the_ticker_syncs_the_thread_even_when_the_card_fails(world):
    world.cog.redraw, world.cog.sync_thread = AsyncMock(side_effect=RuntimeError), AsyncMock()
    world.cog.mark_dirty(5)
    await world.cog.card_ticker.coro(world.cog)
    world.cog.sync_thread.assert_awaited_once_with(5)


async def test_setup_warns_when_threads_are_not_allowed():
    from bot.cogs.setup import cog as setup_cog

    cog = setup_cog.SetupCog(MagicMock())
    i, channel = MagicMock(guild_id=10), MagicMock(mention="#lol")
    i.response.send_message = AsyncMock()
    channel.permissions_for.return_value = discord.Permissions(create_private_threads=False)
    with patch.object(setup_cog.customs_service, "set_config", AsyncMock()):
        await cog.setup_customs.callback(cog, i, channel, None)
    assert "fils privés" in i.response.send_message.await_args.args[0]

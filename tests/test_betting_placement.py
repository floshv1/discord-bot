"""Where a betting card lives: a message in a text channel, or a post of its own in a forum."""

import datetime as dt
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from bot.cogs.betting import placement

KICKOFF = dt.datetime(2026, 12, 5, 19, 0, tzinfo=dt.UTC)  # 20:00 in Paris
MATCH = {"sport": "lol", "competition": "LEC", "home_name": "G2", "away_name": "Fnatic", "start_time": KICKOFF}
CUSTOM = {
    "sport": "custom",
    "competition": "Qui gagne la soirée custom ?",
    "home_name": "Bleus",
    "away_name": "Rouges",
    "start_time": KICKOFF,
}


def tag(name: str, tag_id: int = 1):
    t = MagicMock(spec=discord.ForumTag)
    t.name, t.id = name, tag_id
    return t


def forum(*tags):
    f = MagicMock(spec=discord.ForumChannel)
    f.id = 500
    f.available_tags = list(tags)
    f.get_tag = lambda tag_id: next((t for t in tags if t.id == tag_id), None)
    thread = MagicMock(spec=discord.Thread)
    thread.id = 900
    message = MagicMock(spec=discord.Message)
    message.id = 900
    f.create_thread = AsyncMock(return_value=MagicMock(thread=thread, message=message))
    f.create_tag = AsyncMock()
    return f


def thread_in_forum(archived=False, locked=False):
    t = MagicMock(spec=discord.Thread)
    t.id = 900
    t.archived, t.locked = archived, locked
    t.parent = MagicMock(spec=discord.ForumChannel)
    t.edit = AsyncMock()
    t.delete = AsyncMock()
    return t


def test_match_title_names_both_sides_and_paris_time():
    assert placement.post_title(MATCH) == "G2 vs Fnatic · 05/12 20:00"


def test_custom_title_is_the_question():
    assert placement.post_title(CUSTOM) == "Qui gagne la soirée custom ?"


def test_title_fits_discord_limit():
    long = {**CUSTOM, "competition": "x" * 300}
    assert len(placement.post_title(long)) == 100


@pytest.mark.asyncio
async def test_post_card_in_a_forum_opens_a_tagged_post():
    lol = tag("LoL EU", 7)
    f = forum(lol)
    ids = await placement.post_card(f, MATCH, embed="E", view="V")
    assert ids == (900, 900)
    kwargs = f.create_thread.await_args.kwargs
    assert kwargs["name"] == "G2 vs Fnatic · 05/12 20:00"
    assert kwargs["embed"] == "E" and kwargs["view"] == "V"
    assert kwargs["applied_tags"] == [lol]


@pytest.mark.asyncio
async def test_post_card_without_its_tag_still_posts():
    f = forum()
    await placement.post_card(f, MATCH, embed="E", view="V")
    assert f.create_thread.await_args.kwargs["applied_tags"] == []


@pytest.mark.asyncio
async def test_post_card_in_a_text_channel_sends_a_message():
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 42
    channel.send = AsyncMock(return_value=MagicMock(id=77))
    assert await placement.post_card(channel, MATCH, embed="E", view="V") == (42, 77)


@pytest.mark.asyncio
async def test_ensure_tags_creates_only_the_missing_ones():
    f = forum(tag("lol eu", 1), tag("Foot", 2))
    created = await placement.ensure_tags(f)
    assert sorted(created) == ["LoL Inter", "Perso"]
    names = sorted(c.kwargs["name"] for c in f.create_tag.await_args_list)
    assert names == ["LoL Inter", "Perso"]


@pytest.mark.asyncio
async def test_resolve_falls_back_to_fetch_for_an_archived_thread():
    client = MagicMock()
    client.get_channel.return_value = None
    t = thread_in_forum(archived=True)
    client.fetch_channel = AsyncMock(return_value=t)
    assert await placement.resolve(client, 900) is t


@pytest.mark.asyncio
async def test_resolve_returns_none_when_the_channel_is_gone():
    client = MagicMock()
    client.get_channel.return_value = None
    client.fetch_channel = AsyncMock(side_effect=discord.NotFound(MagicMock(status=404), "gone"))
    assert await placement.resolve(client, 900) is None


@pytest.mark.asyncio
async def test_open_for_edit_unarchives_a_post_but_not_a_locked_one():
    t = thread_in_forum(archived=True)
    await placement.open_for_edit(t)
    t.edit.assert_awaited_once_with(archived=False)
    locked = thread_in_forum(archived=True, locked=True)
    await placement.open_for_edit(locked)
    locked.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_archive_only_touches_forum_posts():
    t = thread_in_forum()
    await placement.archive(t)
    t.edit.assert_awaited_once_with(archived=True, locked=False)
    text = MagicMock(spec=discord.TextChannel)
    await placement.archive(text)  # nothing to do, no error


@pytest.mark.asyncio
async def test_delete_card_removes_the_whole_post_in_a_forum():
    t = thread_in_forum()
    client = MagicMock()
    client.get_channel.return_value = t
    await placement.delete_card(client, {"channel_id": 900, "message_id": 900})
    t.delete.assert_awaited_once()


@pytest.mark.asyncio
async def test_delete_card_removes_the_message_in_a_text_channel():
    channel = MagicMock(spec=discord.TextChannel)
    message = MagicMock()
    message.delete = AsyncMock()
    channel.fetch_message = AsyncMock(return_value=message)
    client = MagicMock()
    client.get_channel.return_value = channel
    await placement.delete_card(client, {"channel_id": 42, "message_id": 77})
    message.delete.assert_awaited_once()

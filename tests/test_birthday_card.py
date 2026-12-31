"""Birthday wishes: one card per member, one message, and the text when the cards cannot go out."""

import datetime as dt
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import discord
import pytest
from PIL import Image

from bot.cogs.birthday import card
from bot.cogs.birthday import cog as birthday_cog
from bot.cogs.shop import catalog, faces
from bot.render.member import Look

NOW = dt.datetime(2027, 1, 5, 0, 0)


def _open(png):
    return Image.open(io.BytesIO(png)).convert("RGB")


def test_birthday_card_is_square():
    assert _open(card.render_birthday(Look("Flo"), 24, 500)).size == (1080, 1080)


def test_birthday_card_shows_the_gift_only_when_paid():
    assert card.render_birthday(Look("Flo"), 24, None) != card.render_birthday(Look("Flo"), 24, 500)


def test_birthday_card_keeps_long_texts_inside():
    flames = catalog.FRAMES["lol2027"]
    look = Look("W" * 32, None, flames.colors, flames.glow, flames.effect, title="W" * 20)
    long, short = _open(card.render_birthday(look, 24, 500)), _open(card.render_birthday(Look("Flo"), 24, 500))
    for box in ((0, 560, 40, 1080), (1040, 560, 1080, 1080)):
        assert long.crop(box).tobytes() == short.crop(box).tobytes()


def _refused():
    return discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Missing Permissions")


async def _wish(ids, *, looks=None, send=None, gifted=True, render=None):
    pool = MagicMock()
    pool.fetchrow = AsyncMock(return_value={"channel_id": 20, "announce_channel_id": None})
    pool.fetch = AsyncMock(return_value=[{"user_id": i, "year": 2003} for i in ids])
    channel = SimpleNamespace(id=20, send=send or AsyncMock())
    bot = MagicMock()
    bot.config.guild_id = 10
    bot.get_guild.return_value.get_channel.return_value = channel
    self = SimpleNamespace(bot=bot)
    self._cards = lambda *a: birthday_cog.BirthdayCog._cards(self, *a)
    if looks is None:
        looks = {i: Look(f"M{i}") for i in ids}
    with (
        patch.object(birthday_cog, "get_pool", return_value=pool),
        patch.object(birthday_cog, "pay_birthday", AsyncMock(return_value=gifted)),
        patch.object(birthday_cog, "mark_coins_dirty"),
        patch.object(faces, "member_looks", AsyncMock(return_value=looks)),
        patch.object(card, "render_birthday", render or MagicMock(return_value=b"png")) as draw,
    ):
        await birthday_cog.BirthdayCog._send_birthday_wishes(self, NOW)
    return channel.send, draw


async def test_wishes_send_one_card_per_member_in_one_message():
    send, draw = await _wish([1, 2])
    (call,) = send.await_args_list
    text = call.args[0]
    assert "Joyeux anniversaire" in text and "<@1> fête ses 24 ans" in text and "<@2>" in text
    assert "+500 pièces" in text
    assert len(call.kwargs["files"]) == 2 and len({f.filename for f in call.kwargs["files"]}) == 2
    mentions = call.kwargs["allowed_mentions"]
    assert {u.id for u in mentions.users} == {1, 2} and not mentions.everyone and not mentions.roles
    assert [c.args for c in draw.call_args_list] == [(Look("M1"), 24, 500), (Look("M2"), 24, 500)]


async def test_unpaid_gift_is_not_announced():
    send, draw = await _wish([1], gifted=False)
    assert "pièces" not in send.await_args.args[0]
    assert draw.call_args.args[2] is None


async def test_wishes_fall_back_to_text_when_cards_fail():
    send, _ = await _wish([1], render=MagicMock(side_effect=OSError("font")))
    assert "<@1>" in send.await_args.args[0] and send.await_args.kwargs["files"] == []


async def test_one_broken_card_does_not_drop_the_others():
    send, _ = await _wish([1, 2, 3], render=MagicMock(side_effect=[b"a", OSError("x"), b"c"]))
    assert len(send.await_args.kwargs["files"]) == 2


@pytest.mark.parametrize("error", [_refused(), TimeoutError(), aiohttp.ClientConnectionError()])
async def test_wishes_are_sent_again_as_text_when_files_do_not_go_through(error):
    send, _ = await _wish([1], send=AsyncMock(side_effect=[error, None]))
    assert send.await_count == 2
    assert "<@1>" in send.await_args.args[0] and not send.await_args.kwargs.get("files")


async def test_a_refused_text_is_not_retried():
    send = AsyncMock(side_effect=_refused())
    with pytest.raises(discord.Forbidden):
        await _wish([1], looks={}, send=send)
    assert send.await_count == 1


async def test_wishes_cap_at_ten_files_and_keep_every_line():
    send, _ = await _wish(range(1, 13))
    assert len(send.await_args.kwargs["files"]) == 10
    assert send.await_args.args[0].count("<@") == 12


async def test_a_member_who_left_keeps_a_line_without_card():
    send, _ = await _wish([1, 2], looks={1: Look("M1")})
    assert len(send.await_args.kwargs["files"]) == 1 and "<@2>" in send.await_args.args[0]

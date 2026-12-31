"""The teams card as a picture: what it shows, when it is sent again, and the text card behind it."""

import datetime as dt
import io
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import discord
import pytest
from PIL import Image, ImageStat

from bot.cogs.customs import cog as customs_cog
from bot.cogs.customs import picture, service
from bot.cogs.customs.lolamis import Person, Slot, Teams
from bot.cogs.customs.picture import Player
from bot.cogs.shop import catalog, faces
from bot.core import discord_utils
from bot.render.member import Look

TEAMS = Teams(tuple(Slot(i, i) for i in range(5)), tuple(Slot(5 + i, i) for i in range(5)), 0.52)


def _team(prefix="P"):
    return [Player(Look(f"{prefix}{i}"), "Or II", False) for i in range(5)]


def _render(blue=None, red=None, winner=None):
    png = picture.render_teams(3, blue or _team("B"), red or _team("R"), 0.52, (2, 1), winner)
    return Image.open(io.BytesIO(png)).convert("RGB")


def _light(img, box):
    return ImageStat.Stat(img.crop(box).convert("L")).mean[0]


def test_render_teams_size_and_sides():
    img = _render()
    assert img.size == (1600, 900)
    r, _, b = img.getpixel((10, 20))
    assert b > r
    r, _, b = img.getpixel((1590, 20))
    assert r > b


@pytest.mark.parametrize("winner, loser", [("blue", (800, 140, 1600, 900)), ("red", (0, 140, 800, 900))])
def test_loser_side_is_dimmed(winner, loser):
    assert _light(_render(winner=winner), loser) <= 0.75 * _light(_render(), loser)


def test_winner_side_rows_are_untouched():
    rows = (0, 140, 740, 900)
    assert _render(winner="blue").crop(rows).tobytes() == _render().crop(rows).tobytes()


def test_lane_pills_are_not_cut_by_the_veil():
    for half in ((755, 190, 799, 234), (801, 190, 845, 234)):  # the letters keep their full brightness
        won, plain = (_render(winner=w).crop(half).convert("L").getextrema()[1] for w in ("blue", None))
        assert won == plain


def test_long_names_titles_and_effects_stay_on_their_side():
    flames = catalog.FRAMES["lol2027"]
    look = Look("W" * 32, None, flames.colors, flames.glow, flames.effect, title="W" * 20, name_color=(255, 140, 30))
    blue = [Player(look, "Grand Maître 1200 LP", False)] * 5
    # The strip between the longest allowed text and the lane pill looks the same whatever the players.
    strip = (741, 141, 750, 899)
    assert _render(blue=blue).crop(strip).tobytes() == _render().crop(strip).tobytes()


def test_guest_without_title_or_rank_is_centred():
    guests = [Player(Look("HHHH"), None, True)] * 5
    img, empty = _render(blue=guests), _render(blue=[Player(Look(" "), None, True)] * 5)
    box = (210, 142, 740, 278)  # first row, text area
    changed = [
        y
        for y in range(box[1], box[3])
        if any(img.getpixel((x, y)) != empty.getpixel((x, y)) for x in range(box[0], box[2], 2))
    ]
    assert abs((changed[0] + changed[-1]) / 2 - 210) <= 6


# --- edit_if_changed --------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _fresh():
    discord_utils._last_render.clear()
    discord_utils._edit_cooldown.clear()
    faces._avatars.clear()


def _message():
    return SimpleNamespace(id=30, edit=AsyncMock())


async def _edit(message, **kw):
    return await discord_utils.edit_if_changed(message, label="x", embed=discord.Embed(title="t"), view=None, **kw)


async def test_edit_if_changed_skips_same_picture():
    m = _message()
    assert await _edit(m, picture=b"one", picture_name="a.png")
    assert not await _edit(m, picture=b"one", picture_name="a.png")
    assert await _edit(m, picture=b"two", picture_name="a.png")
    assert m.edit.await_count == 2
    (sent,) = m.edit.await_args.kwargs["attachments"]
    assert sent.filename == "a.png" and sent.fp.read() == b"two"


async def test_edit_if_changed_none_picture_removes_attachments():
    m = _message()
    await _edit(m, picture=None)
    assert m.edit.await_args.kwargs["attachments"] == []


async def test_edit_if_changed_leaves_attachments_alone_by_default():
    m = _message()
    await _edit(m)
    assert "attachments" not in m.edit.await_args.kwargs


# --- the cog ----------------------------------------------------------------------------------


def _custom(**kw):
    return {
        "id": 5,
        "guild_id": 10,
        "organiser_id": 1,
        "channel_id": 20,
        "message_id": 30,
        "mode": "fixed",
        "start_at": dt.datetime(2026, 11, 22, 20, tzinfo=dt.UTC),
        "status": "teams",
    } | kw


@pytest.fixture
def cog():
    bot = MagicMock()
    bot.get_guild.return_value = SimpleNamespace(id=10, me=object(), get_member=lambda _: None)
    c = customs_cog.CustomsCog(bot)
    c.client = MagicMock()
    c._persons_at = float("inf")
    c._persons = {i: Person(i, f"P{i}", "Or II", str(10**17 + i) if i else None) for i in range(10)}
    return c


async def _card(cog, winner=None, looks=None, **custom):
    game = {
        "number": 1,
        "teams": json.dumps(TEAMS.to_json()),
        "winner": winner,
        "lolamis_game_id": None,
        "series": 1,
        "format": "balanced",
    }
    with (
        patch.multiple(service, get=AsyncMock(return_value=_custom(**custom)), games=AsyncMock(return_value=[game])),
        patch.object(faces, "member_looks", AsyncMock(return_value=looks or {})),
    ):
        return await cog.render(5)


async def test_teams_card_carries_the_picture(cog):
    embed, view, png = await _card(cog)
    assert embed.image.url == f"attachment://{picture.FILENAME}"
    assert not embed.fields and view is not None
    assert png.startswith(b"\x89PNG")


async def test_players_are_in_lane_order_with_their_look(cog):
    look = Look("Flo", title="Le Roi")
    with patch.object(picture, "render_teams", return_value=b"png") as draw:
        await _card(cog, looks={10**17 + 1: look})
    _, blue, red, p_blue, _, _ = draw.call_args.args
    assert blue[0] == Player(Look("P0"), "Or II", True)  # no Discord account: a guest
    assert blue[1] == Player(look, "Or II", False)
    assert blue[2] == Player(Look("P2"), "Or II", False)  # linked, but left the server
    assert [p.look.name for p in red] == ["P5", "P6", "P7", "P8", "P9"] and p_blue == 0.52


async def test_teams_card_falls_back_to_text_when_the_picture_fails(cog):
    with patch.object(picture, "render_teams", side_effect=OSError("font")):
        embed, _, png = await _card(cog)
    assert png is None and embed.image.url is None
    assert f"<@{10**17 + 1}>" in embed.fields[0].value


async def test_no_picture_without_the_attach_permission(cog):
    channel = cog.bot.get_channel.return_value
    channel.permissions_for.return_value = discord.Permissions(send_messages=True)
    embed, _, png = await _card(cog)
    assert png is None and embed.fields


async def test_unrecorded_footer_stays_with_the_picture(cog):
    embed, _, png = await _card(cog, winner="blue")
    assert png and "non enregistré" in embed.footer.text


async def test_closed_card_drops_the_picture(cog):
    embed, view, png = await _card(cog, status="done")
    assert png is None and view is None and embed.image.url is None


async def test_redraw_sends_the_picture(cog):
    message = _message()
    cog.bot.get_channel.return_value.get_partial_message.return_value = message
    game = {
        "number": 1,
        "teams": json.dumps(TEAMS.to_json()),
        "winner": None,
        "lolamis_game_id": None,
        "series": 1,
        "format": "balanced",
    }
    with (
        patch.multiple(service, get=AsyncMock(return_value=_custom()), games=AsyncMock(return_value=[game])),
        patch.object(faces, "member_looks", AsyncMock(return_value={})),
    ):
        await cog.redraw(5)
    await_kwargs = message.edit.await_args.kwargs
    assert [f.filename for f in await_kwargs["attachments"]] == [picture.FILENAME]


# --- an edit Discord does not take -------------------------------------------------------------


def _http(status):
    return discord.HTTPException(SimpleNamespace(status=status, reason="x"), "x")


async def _tick(cog, message, times=1):
    cog.bot.get_channel.return_value.get_partial_message.return_value = message
    game = {
        "number": 1,
        "teams": json.dumps(TEAMS.to_json()),
        "winner": None,
        "lolamis_game_id": None,
        "series": 1,
        "format": "balanced",
    }
    with (
        patch.multiple(service, get=AsyncMock(return_value=_custom()), games=AsyncMock(return_value=[game])),
        patch.object(faces, "member_looks", AsyncMock(return_value={})),
        patch.object(picture, "render_teams", return_value=b"png") as draw,
    ):
        for _ in range(times):
            await cog.card_ticker.coro(cog)
    return draw


@pytest.mark.parametrize("error", [_http(413), _http(500), TimeoutError(), aiohttp.ClientConnectionError()])
async def test_a_refused_picture_becomes_the_text_card_at_once(cog, error):
    message = SimpleNamespace(id=30, edit=AsyncMock(side_effect=[error, None]))
    cog.mark_dirty(5)
    await _tick(cog, message)
    last = message.edit.await_args.kwargs
    assert message.edit.await_count == 2
    assert last["attachments"] == [] and len(last["embed"].fields) == 2
    assert not cog._dirty


async def test_a_rate_limited_card_is_retried_after_the_pause_without_redrawing(cog):
    message = SimpleNamespace(id=30, edit=AsyncMock(side_effect=[_http(429), None]))
    cog.mark_dirty(5)
    draw = await _tick(cog, message, times=3)
    assert message.edit.await_count == 1 and draw.call_count == 1 and cog._dirty == {5}
    discord_utils._edit_cooldown[30] = 0
    await _tick(cog, message)
    assert message.edit.await_count == 2 and not cog._dirty


async def test_an_outage_is_retried_later_but_a_lasting_refusal_is_not(cog):
    message = SimpleNamespace(id=30, edit=AsyncMock(side_effect=_http(500)))
    cog.mark_dirty(5)
    await _tick(cog, message, times=3)
    assert message.edit.await_count == 2 and cog._dirty == {5}  # picture, text, then a pause
    discord_utils._edit_cooldown.clear()
    message.edit = AsyncMock(side_effect=_http(403))
    await _tick(cog, message, times=3)
    assert message.edit.await_count == 2 and not cog._dirty


def test_long_title_and_rank_stay_readable():
    with patch.object(picture, "pill", wraps=picture.pill) as drawn:
        _render(blue=[Player(Look("A", title="W" * 20), "Grand Maître 1200 LP", False)] * 5)
    assert min(c.args[5] for c in drawn.call_args_list) >= 22

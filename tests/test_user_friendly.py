"""What members read and see: no overlap, no dead end without a reason, French birthdays."""

import asyncio
import datetime as dt
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image

from bot.cogs.birthday import cog as birthday_cog
from bot.cogs.customs import embeds
from bot.cogs.customs.lolamis import Slot, Teams
from bot.cogs.shop import catalog, fitting, requests_ui, showcase
from bot.cogs.shop.service import CheckoutResult
from bot.cogs.shop.style import ProfileStyle
from bot.cogs.shop.views import FittingRoomView, ShopView


def _height():
    return Image.open(io.BytesIO(showcase.render_showcase())).height


def test_the_shop_window_grows_with_its_titles():
    # The production font is wider than the one on Windows: the titles take one more row there.
    before = _height()
    more = catalog.TITLES | {f"t{i}": "Un titre assez long" for i in range(12)}
    with patch.dict(catalog.TITLES, more):
        assert _height() >= before + 120


def _texts(view):
    return "\n".join(c.content for c in view.walk_children() if hasattr(c, "content"))


def _shop(**kw):
    base = {"owner_id": 1, "owned": {}, "balance": 1500, "open_fitting": AsyncMock(), "buy": AsyncMock()}
    return ShopView(**(base | kw))


def test_shop_says_what_is_missing_and_which_page():
    text = _texts(_shop())  # colours cost 2 000
    assert "Il te manque 500 🪙" in text and "Page 1/" in text
    assert "Il te manque" not in _texts(_shop(balance=100_000))


def test_shop_explains_the_fifth_badge_slot():
    slot5 = catalog.BY_KEY["badge_slot:5"]
    assert "4e emplacement" in fitting.hint(slot5, {}, 100_000)
    assert fitting.hint(slot5, {"badge_slot:4": 1, "badge_slot:5": 1}, 0) == ""


def test_requests_page_says_what_is_missing():
    assert "Il te manque 6 500 🪙" in _texts(_shop(ask=AsyncMock(), category=requests_ui.CATEGORY))


async def test_a_gift_that_empties_the_wallet_shows_zero():
    state = fitting.FittingState(trial=ProfileStyle(frame="frame:neon"), owned={}, collection=[], balance=3000)
    actions = SimpleNamespace(gift=AsyncMock(return_value=CheckoutResult(True, "ok", total=3000, balance=0)))
    room = FittingRoomView(owner_id=1, state=state, actions=actions, limiter=fitting.RenderLimiter(3))
    interaction = MagicMock()
    interaction.response.is_done.return_value = True
    interaction.edit_original_response = AsyncMock()
    await room.on_gift(interaction, recipient_id=2)
    assert room.state.balance == 0


def test_the_teams_embed_does_not_repeat_the_picture():
    side = tuple(Slot(i, i) for i in range(5))
    kw = dict(number=1, teams=Teams(side, side, 0.5), names={}, ranks={}, winner=None, score=(0, 0))
    assert embeds.build_teams_embed({}, **kw, picture="a.png").description is None
    assert "Équilibre" in embeds.build_teams_embed({}, **kw).description


# --- birthdays ---------------------------------------------------------------------------------


async def _set(day, month, year):
    pool = MagicMock()
    pool.execute = AsyncMock()
    interaction = MagicMock()
    interaction.response.send_message = AsyncMock()
    self = SimpleNamespace(_update_upcoming_embed=AsyncMock(), _update_month_embed=AsyncMock())
    with patch.object(birthday_cog, "get_pool", return_value=pool):
        await birthday_cog.BirthdayCog.birthday_set.callback(self, interaction, day, month, year)
    return pool.execute.await_count, interaction.response.send_message.await_args.args[0]


@pytest.mark.parametrize("date", [(31, 2, 2002), (31, 4, 2002), (0, 1, 2002), (1, 13, 2002), (29, 2, 2001)])
async def test_a_date_that_does_not_exist_is_refused(date):
    saved, text = await _set(*date)
    assert not saved and "n'existe pas" in text


async def test_a_birth_year_in_the_future_or_too_old_is_refused():
    for year in (2099, 1850):
        saved, text = await _set(1, 1, year)
        assert not saved and "année" in text


async def test_a_real_date_is_saved_in_french():
    saved, text = await _set(29, 2, 2004)
    assert saved and "enregistré" in text and "29/02/2004" in text


@pytest.mark.parametrize(
    "today, days",
    [(dt.date(2027, 2, 28), [28, 29, 30, 31]), (dt.date(2028, 2, 28), [28]), (dt.date(2028, 2, 29), [29, 30, 31])],
)
def test_february_29_is_wished_every_year(today, days):
    assert birthday_cog.wished_days(today) == days


def test_day_labels_are_french():
    assert [birthday_cog._days_label(n) for n in (0, 1, 5, -3)] == [
        "aujourd'hui 🎂",
        "demain",
        "dans 5 jours",
        "passé",
    ]


async def test_the_month_card_keeps_the_age_of_a_birthday_already_past():
    today = dt.datetime.now(birthday_cog.PARIS_TZ).date()
    pool, message = MagicMock(), MagicMock(edit=AsyncMock())
    pool.fetchrow = AsyncMock(return_value={"channel_id": 1, "month_message_id": 2})
    pool.fetch = AsyncMock(
        return_value=[{"user_id": 1, "username": "flo", "day": today.day, "month": today.month, "year": 2003}]
    )
    bot = MagicMock()
    bot.get_guild.return_value.get_channel.return_value.fetch_message = AsyncMock(return_value=message)
    with patch.object(birthday_cog, "get_pool", return_value=pool):
        await birthday_cog.BirthdayCog._update_month_embed(SimpleNamespace(bot=bot))
    embed = message.edit.await_args.kwargs["embed"]
    assert f"{today.year - 2003} ans" in embed.fields[0].value and "nniversaires" in embed.title


def test_help_lists_the_items_a_moderator_validates():
    from bot.cogs.help.embeds import build_help_embed

    embed = build_help_embed({}, is_mod=False)
    assert "Sur demande" in "\n".join(f.value for f in embed.fields)


def test_pictures_never_draw_a_name_the_font_cannot():
    from bot.cogs.shop import faces

    assert faces.drawable_name("🔥🔥", "flo") == "flo"


# --- the fitting room shows itself, the shop keeps up ------------------------------------------


def _room(render, every=0.0):
    state = fitting.FittingState(trial=ProfileStyle(), owned={}, collection=[], balance=9000)
    actions = SimpleNamespace(render=render, apply=AsyncMock())
    return FittingRoomView(owner_id=1, state=state, actions=actions, limiter=fitting.RenderLimiter(every))


def _click():
    i = MagicMock()
    done = []
    i.response.is_done = lambda: bool(done)
    i.response.edit_message = AsyncMock(side_effect=lambda **_: done.append(1))
    i.response.defer = AsyncMock(side_effect=lambda: done.append(1))
    i.edit_original_response = AsyncMock()
    return i


async def test_each_choice_in_the_fitting_room_shows_the_result():
    room = _room(AsyncMock(return_value=b"png"))
    i = _click()
    await room.on_select(i, "frame", "frame:neon")
    i.response.edit_message.assert_awaited_once()  # the choice at once, the picture right after
    assert len(i.edit_original_response.await_args.kwargs["attachments"]) == 1
    assert "Aperçu" not in _texts(room)


async def test_only_the_last_of_several_quick_choices_is_drawn():
    render = AsyncMock(return_value=b"png")
    room = _room(render, every=0.05)
    await room.on_select(_click(), "frame", "frame:dore")
    await asyncio.gather(
        room.on_select(_click(), "frame", "frame:neon"), room.on_select(_click(), "title", "title:stratege")
    )
    assert render.await_count == 2
    assert render.await_args.args[0] == room.state.trial and room.state.trial.title == "title:stratege"


async def test_a_failed_preview_says_so_and_can_be_retried():
    room = _room(AsyncMock(side_effect=[RuntimeError("boom"), b"png"]))
    await room.on_select(_click(), "frame", "frame:neon")
    assert "Aperçu indisponible" in _texts(room)
    assert room.preview_button in list(room.walk_children())
    await room.on_preview(_click())
    assert room.state.image == b"png" and room.preview_button not in list(room.walk_children())


async def test_the_shop_reads_the_balance_again_at_every_click():
    shop = _shop(balance=9000, reload=AsyncMock(return_value=({"frame:neon": 1}, 1000)))
    i = _click()
    i.data = {"values": ["cadre"]}
    await shop._on_category(i)
    assert "1 000" in _texts(shop) and shop.owned == {"frame:neon": 1}

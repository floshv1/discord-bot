"""Defects found on 31/12, before the launch: the shop window, a gift's balance, impossible birthdays."""

import datetime as dt
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image

from bot.cogs.birthday import cog as birthday_cog
from bot.cogs.shop import catalog, fitting, showcase
from bot.cogs.shop.service import CheckoutResult
from bot.cogs.shop.style import ProfileStyle
from bot.cogs.shop.views import FittingRoomView


def _height():
    return Image.open(io.BytesIO(showcase.render_showcase())).height


def test_the_shop_window_grows_with_its_titles():
    # The production font is wider than the one on Windows: the titles take one more row there.
    before = _height()
    more = catalog.TITLES | {f"t{i}": "Un titre assez long" for i in range(12)}
    with patch.dict(catalog.TITLES, more):
        assert _height() >= before + 120


async def test_a_gift_that_empties_the_wallet_shows_zero():
    state = fitting.FittingState(trial=ProfileStyle(frame="frame:neon"), owned={}, collection=[], balance=3000)
    actions = SimpleNamespace(gift=AsyncMock(return_value=CheckoutResult(True, "ok", total=3000, balance=0)))
    room = FittingRoomView(owner_id=1, state=state, actions=actions, limiter=fitting.RenderLimiter(3))
    interaction = MagicMock()
    interaction.response.is_done.return_value = True
    interaction.edit_original_response = AsyncMock()
    await room.on_gift(interaction, recipient_id=2)
    assert room.state.balance == 0


async def _set(day, month, year):
    pool = MagicMock()
    pool.execute = AsyncMock()
    interaction = MagicMock()
    interaction.response.send_message = AsyncMock()
    self = SimpleNamespace(_update_upcoming_embed=AsyncMock(), _update_month_embed=AsyncMock())
    with patch.object(birthday_cog, "get_pool", return_value=pool):
        await birthday_cog.BirthdayCog.birthday_set.callback(self, interaction, day, month, year)
    return pool.execute.await_count


@pytest.mark.parametrize(
    "date", [(31, 2, 2002), (31, 4, 2002), (0, 1, 2002), (1, 13, 2002), (29, 2, 2001), (1, 1, 2099), (1, 1, 1850)]
)
async def test_impossible_dates_are_refused(date):
    assert await _set(*date) == 0


async def test_february_29_is_accepted_and_wished_every_year():
    assert await _set(29, 2, 2004) == 1
    assert 29 in birthday_cog.wished_days(dt.date(2027, 2, 28))
    assert birthday_cog.wished_days(dt.date(2028, 2, 28)) == [28]
    assert 29 in birthday_cog.wished_days(dt.date(2028, 2, 29))

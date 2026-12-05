"""Before the first season opens, prod must look exactly like the old bot: the code can be merged
in December and launched on 1 January without anyone seeing the new economy early."""

import datetime as dt
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.currency import service as currency_service
from bot.cogs.currency.embeds import build_panel_embed
from bot.cogs.help.embeds import build_help_embed
from bot.cogs.loldle import rules as loldle_rules
from bot.cogs.loldle import service as loldle_service
from bot.cogs.loldle.views import GameView

SEASON = {"id": 1, "number": 1, "started_at": dt.datetime(2027, 1, 1, tzinfo=dt.UTC)}


def _text(embed) -> str:
    return "\n".join(f"{f.name}\n{f.value}" for f in embed.fields)


# --- LoLdle hint prices ---------------------------------------------------------------------


def test_hint_prices_before_and_after_launch():
    assert loldle_rules.hint_prices(False) == {"spell": 25, "splash": 50, "letter": 100}
    assert loldle_rules.hint_prices(True) == {"spell": 100, "splash": 150, "letter": 200}


@pytest.mark.asyncio
async def test_current_hint_prices_follow_the_season():
    with patch.object(loldle_service.levels_service, "active_season", AsyncMock(return_value=None)):
        assert (await loldle_service.current_hint_prices(1))["spell"] == 25
    with patch.object(loldle_service.levels_service, "active_season", AsyncMock(return_value=SEASON)):
        assert (await loldle_service.current_hint_prices(1))["spell"] == 100


def test_hint_buttons_show_the_given_prices():
    view = GameView(dt.date(2026, 12, 10), set(), 5, False, prices=loldle_rules.hint_prices(False))
    assert [b.label.split("· ")[1] for b in view.children] == ["25 🪙", "50 🪙", "100 🪙"]


# --- starting balance -----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_new_wallets_start_with_1000_before_launch_and_0_after():
    conn = AsyncMock()
    conn.fetchval.return_value = False
    assert await currency_service.starting_balance(conn, 1) == 1000
    conn.fetchval.return_value = True
    assert await currency_service.starting_balance(conn, 1) == 0


@pytest.mark.asyncio
async def test_locked_wallet_creation_also_checks_the_season():
    conn = AsyncMock()
    conn.fetchrow.return_value = {"balance": 1000}
    await currency_service.get_balance_locked(conn, guild_id=1, user_id=7)
    insert = conn.execute.await_args_list[0].args[0]
    assert "FROM seasons" in insert


def test_currency_panel_text_matches_the_economy():
    assert "1,000" in build_panel_embed(launched=False).description
    assert "1,000" not in build_panel_embed(launched=True).description


# --- /help -----------------------------------------------------------------------------------


def test_help_hides_the_new_features_before_launch():
    channels = {"levels": "#niveaux", "rankings": "#classements"}
    text = _text(build_help_embed(channels, is_mod=False, launched=False))
    assert "/profil" not in text and "Ma position" not in text and "/boutique" not in text


def test_help_lists_the_shop_once_launched():
    # The shop has no channel: it used to need one, so it never showed at all.
    assert "/boutique" in _text(build_help_embed({}, is_mod=False, launched=True))


# --- /donner, achievements, rankings ------------------------------------------------------------


@pytest.mark.asyncio
async def test_give_is_closed_before_launch():
    from bot.cogs.shop import cog as shop_cog

    c = shop_cog.ShopCog(MagicMock())
    i = MagicMock()
    i.guild_id = 1
    i.response.send_message = AsyncMock()
    member = MagicMock(bot=False)
    with (
        patch.object(shop_cog.levels_service, "active_season", AsyncMock(return_value=None)),
        patch.object(shop_cog.service, "give", AsyncMock()) as give,
    ):
        await c.give.callback(c, i, member, 500)
    give.assert_not_awaited()
    assert i.response.send_message.await_args.args[0] == shop_cog.CLOSED


@pytest.mark.asyncio
async def test_achievements_stay_silent_before_launch():
    from bot.cogs.achievements import cog as ach_cog

    bot = MagicMock()
    bot.config.guild_id = 1
    c = ach_cog.AchievementsCog(bot)
    with (
        patch.object(ach_cog.levels_service, "active_season", AsyncMock(return_value=None)),
        patch.object(ach_cog.service, "check", AsyncMock(return_value=["x"])) as check,
        patch.object(ach_cog.service, "metrics", AsyncMock(return_value={})) as metrics,
    ):
        await c.check_and_announce(1, 42)
        await c.night_sweep.coro(c)
    check.assert_not_awaited()
    metrics.assert_not_awaited()


@pytest.mark.asyncio
async def test_rankings_are_not_published_before_launch():
    from bot.cogs.rankings import cog as rankings_cog

    bot = MagicMock()
    bot.config.guild_id = 1
    pool = MagicMock()
    pool.fetchrow = AsyncMock(return_value={"channel_id": 5})
    with (
        patch.object(rankings_cog, "get_pool", return_value=pool),
        patch.object(rankings_cog.service, "active_season", AsyncMock(return_value=None)),
        patch.object(rankings_cog, "publish", AsyncMock()) as publish,
    ):
        await rankings_cog.RankingsCog(bot).refresh_boards(1)
    publish.assert_not_awaited()


@pytest.mark.asyncio
async def test_locked_wallet_creation_casts_its_case_parameters():
    # Postgres cannot infer the type of a bare $n inside CASE: it guesses text and the INSERT
    # into a BIGINT column fails (seen on the test server at the scheduled launch).
    conn = AsyncMock()
    conn.fetchrow.return_value = {"balance": 1000}
    await currency_service.get_balance_locked(conn, guild_id=1, user_id=7)
    insert = conn.execute.await_args_list[0].args[0]
    assert "THEN $3::BIGINT ELSE $4::BIGINT" in insert

"""Forum mode, hardened: a Discord error on a post must never stop the betting loops."""

import datetime as dt
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.cogs.betting import cog as betting_cog
from bot.cogs.betting import placement, views
from bot.cogs.setup import cog as setup_cog

KICKOFF = dt.datetime(2026, 12, 5, 19, 0, tzinfo=dt.UTC)
MARKET = {
    "id": 1,
    "guild_id": 10,
    "status": "locked",
    "channel_id": 900,
    "message_id": 900,
    "sport": "lol",
    "competition": "LEC",
    "home_name": "G2",
    "away_name": "Fnatic",
    "start_time": KICKOFF,
    "provider": "custom",
    "creator_user_id": 5,
}


def _http_error(cls=discord.HTTPException):
    return cls(MagicMock(status=400), "Thread is archived")


def locked_archived_post():
    t = MagicMock(spec=discord.Thread)
    t.id = 900
    t.archived, t.locked = True, True
    t.parent = MagicMock(spec=discord.ForumChannel)
    t.edit = AsyncMock()
    card = MagicMock()
    card.edit = AsyncMock(side_effect=_http_error())
    t.fetch_message = AsyncMock(return_value=card)
    return t


@pytest.mark.asyncio
async def test_a_discord_error_on_the_card_does_not_escape_the_refresh():
    # An exception here stops lock_ticker for good (tasks.loop), and bets stay open after kickoff.
    client = MagicMock()
    client.get_channel.return_value = locked_archived_post()
    with (
        patch.object(views.service, "get_market", AsyncMock(return_value=MARKET)),
        patch.object(views.service, "get_bets", AsyncMock(return_value=[])),
        patch.object(views, "build_market_embed", return_value="E"),
    ):
        await views.refresh_market_message(client, 1)  # must not raise


def test_required_permissions_include_reading_and_embeds():
    assert "read_message_history" in placement.REQUIRED
    assert "embed_links" in placement.REQUIRED


def _forum(*tags):
    f = MagicMock(spec=discord.ForumChannel)
    f.available_tags = list(tags)
    made = MagicMock()
    made.thread.id, made.message.id = 900, 900
    f.create_thread = AsyncMock(return_value=made)

    async def create_tag(*, name, emoji):
        t = MagicMock(spec=discord.ForumTag)
        t.name = name
        f.available_tags.append(t)
        return t

    f.create_tag = AsyncMock(side_effect=create_tag)
    return f


@pytest.mark.asyncio
async def test_posts_stay_up_for_a_week():
    f = _forum()
    await placement.post_card(f, MARKET, embed="E", view="V")
    assert f.create_thread.await_args.kwargs["auto_archive_duration"] == 10080


@pytest.mark.asyncio
async def test_a_missing_tag_is_created_before_posting():
    # A forum that requires tags refuses an untagged post.
    f = _forum()
    await placement.post_card(f, MARKET, embed="E", view="V")
    applied = f.create_thread.await_args.kwargs["applied_tags"]
    assert [t.name for t in applied] == ["LoL EU"]


@pytest.mark.asyncio
async def test_the_creator_reminder_reaches_an_archived_post():
    post = MagicMock(spec=discord.Thread)
    post.id = 900
    post.send = AsyncMock()
    post.fetch_message = AsyncMock(return_value=MagicMock())
    client = MagicMock()
    client.get_channel.return_value = None  # archived threads leave the cache
    client.fetch_channel = AsyncMock(return_value=post)
    bets = [{"user_id": 7, "amount": 100, "outcome": "home"}]
    with (
        patch.object(views.service, "get_bets", AsyncMock(return_value=bets)),
        patch.object(views.service, "creator_holds_gavel", return_value=True),
    ):
        await views.remind_to_settle(client, MARKET)
    post.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_setup_betting_forgets_the_previous_programme_post():
    bot = MagicMock()
    bot.cogs.get.return_value = None
    cog = setup_cog.SetupCog(bot)
    channel = MagicMock(spec=discord.TextChannel)
    channel.id, channel.mention = 42, "<#42>"
    interaction = MagicMock()
    interaction.guild_id = 10
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    with (
        patch.object(setup_cog.betting_service, "set_betting_channel", AsyncMock()),
        patch.object(setup_cog.betting_service, "get_category_channels", AsyncMock(return_value={})),
        patch.object(setup_cog.betting_service, "set_category_channels", AsyncMock()),
        patch.object(setup_cog.betting_service, "set_forum_board", AsyncMock()) as forget,
    ):
        await cog.setup_betting.callback(cog, interaction, channel, None, None, None, None, None)
    forget.assert_awaited_once_with(10, None)


@pytest.mark.asyncio
async def test_bet_create_answers_even_if_the_card_cannot_be_posted():
    bot = MagicMock()
    with patch.object(betting_cog.BettingCog, "__init__", lambda self, bot: None):
        cog = betting_cog.BettingCog(bot)
    cog.bot = bot
    interaction = MagicMock()
    interaction.guild_id = 10
    interaction.user.id = 5
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    forum = _forum()
    forum.create_thread.side_effect = _http_error()
    interaction.guild.get_channel.return_value = forum
    with (
        patch.object(betting_cog.service, "charge_creation_fee", AsyncMock(return_value=(True, 900))),
        patch.object(betting_cog.service, "get_channel_for_category", AsyncMock(return_value=500)),
        patch.object(betting_cog.service, "create_custom_market", AsyncMock(return_value=1)),
        patch.object(betting_cog.service, "seed_market", AsyncMock()),
        patch.object(betting_cog.service, "get_market", AsyncMock(return_value=MARKET)),
        patch.object(betting_cog.service, "get_bets", AsyncMock(return_value=[])),
        patch.object(betting_cog, "build_market_embed", return_value="E"),
        patch.object(betting_cog, "mark_dirty"),
    ):
        await cog.bet_create.callback(cog, interaction, "Qui gagne ?", "Bleus", "Rouges", 2)
    interaction.followup.send.assert_awaited()
    assert "publiée" in interaction.followup.send.await_args.args[0]

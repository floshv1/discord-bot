"""/setup betting with a forum: tags prepared, per-category channels dropped, missing rights named."""

from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.cogs.betting import placement
from bot.cogs.betting.providers.football_data import COMPETITIONS
from bot.cogs.setup import cog as setup_cog


def test_champions_league_is_no_longer_followed():
    assert "CL" not in COMPETITIONS
    assert set(COMPETITIONS) == {"WC", "EC"}


def test_missing_permissions_are_named_in_french():
    forum = MagicMock(spec=discord.ForumChannel)
    forum.permissions_for.return_value = discord.Permissions(view_channel=True, send_messages=True)
    missing = placement.missing_permissions(forum, MagicMock())
    assert missing == [
        "Voir les anciens messages",
        "Intégrer des liens",
        "Envoyer des messages dans les fils",
        "Gérer les fils",
        "Gérer les salons",
    ]


def test_no_missing_permission_for_an_admin():
    forum = MagicMock(spec=discord.ForumChannel)
    forum.permissions_for.return_value = discord.Permissions.all()
    assert placement.missing_permissions(forum, MagicMock()) == []


@pytest.mark.asyncio
async def test_setup_with_a_forum_prepares_tags_and_drops_category_routes():
    bot = MagicMock()
    bot.cogs.get.return_value = None
    cog = setup_cog.SetupCog(bot)
    forum = MagicMock(spec=discord.ForumChannel)
    forum.id = 500
    forum.mention = "<#500>"
    forum.permissions_for.return_value = discord.Permissions.all()
    foot = MagicMock(spec=discord.TextChannel)
    foot.id = 11
    interaction = MagicMock()
    interaction.guild_id = 10
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()

    with (
        patch.object(setup_cog.betting_service, "set_betting_channel", AsyncMock()) as set_channel,
        patch.object(setup_cog.betting_service, "get_category_channels", AsyncMock(return_value={})),
        patch.object(setup_cog.betting_service, "set_category_channels", AsyncMock()) as set_routes,
        patch.object(setup_cog.placement, "ensure_tags", AsyncMock(return_value=["Perso"])) as ensure,
        patch.object(setup_cog.betting_service, "set_forum_board", AsyncMock()),
    ):
        await cog.setup_betting.callback(cog, interaction, forum, None, foot, None, None, None)

    set_channel.assert_awaited_once_with(10, 500, None)
    ensure.assert_awaited_once_with(forum)
    set_routes.assert_awaited_once_with(10, {})
    text = interaction.followup.send.await_args.args[0]
    assert "forum" in text.lower()
    assert "ignoré" in text

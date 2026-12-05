from __future__ import annotations

import discord

from bot.db.client import get_pool


def mark_dirty(client: discord.Client) -> None:
    """Flag the currency leaderboard as stale after a balance change.

    The cog's ticker redraws it on the next tick. This is a flag rather than an immediate
    edit so that a flurry of bets settling at once results in one message edit, not twenty.
    Lives in its own module so both the currency views and the betting cog can call it
    without importing the cog (which imports the views).
    """
    cog = client.get_cog("CurrencyCog")
    if cog is not None:
        cog.mark_leaderboard_dirty()


async def refresh_currency_panel(client: discord.Client, guild_id: int) -> None:
    """Rewrite the pinned "Claim" panel once the season opens: its text describes the economy."""
    from bot.cogs.currency.embeds import build_panel_embed

    row = await get_pool().fetchrow(
        "SELECT channel_id, panel_message_id FROM currency_leaderboard WHERE guild_id = $1", guild_id
    )
    if not row or not row["panel_message_id"]:
        return
    channel = client.get_channel(row["channel_id"])
    if channel is None:
        return
    try:
        message = await channel.fetch_message(row["panel_message_id"])
        await message.edit(embed=build_panel_embed(launched=True))
    except discord.HTTPException:
        pass  # the panel was deleted by hand: /setup currency posts a new one

"""Shop news (limited editions) go to the levels announcement channel."""

from __future__ import annotations

from typing import Any

import discord
from loguru import logger

from bot.cogs.levels import service as levels_service


async def announce(bot: Any, guild_id: int, text: str) -> None:
    """Post `text` without pinging anyone. Never raises: an announcement is never worth a failure."""
    try:
        config = await levels_service.get_config(guild_id)
        channel = bot.get_channel((config or {}).get("announce_channel_id") or 0)
        if channel is None:
            return
        await channel.send(text, allowed_mentions=discord.AllowedMentions.none())
    except Exception:
        logger.exception("Shop: could not post an announcement")

"""A season launch set in advance (/saison-admin programmer), run by the levels ticker.

At the chosen time the bot cancels and refunds every open bet (their stakes would be wiped by
the reset anyway), then opens the season: nobody has to be awake at midnight on 1 January.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any
from zoneinfo import ZoneInfo

from loguru import logger

from bot.cogs.betting import service as betting_service
from bot.cogs.betting.views import announce_result_to_staff, dm_bettors, refresh_market_message
from bot.cogs.currency.leaderboard import mark_dirty as mark_coins_dirty
from bot.cogs.levels import seasons
from bot.db.client import get_pool

PARIS = ZoneInfo("Europe/Paris")
_DATE = re.compile(r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*$")
_TIME = re.compile(r"^\s*(\d{1,2})\s*(?:[:h]\s*(\d{2})?)?\s*$", re.IGNORECASE)


def parse_paris(date_text: str, time_text: str) -> dt.datetime | None:
    """ "01/01/2027" + "00:00" (or "0h", "20h30") in Paris time, as UTC; None if unreadable."""
    d, t = _DATE.match(date_text or ""), _TIME.match(time_text or "")
    if not d or not t:
        return None
    try:
        local = dt.datetime(int(d[3]), int(d[2]), int(d[1]), int(t[1]), int(t[2] or 0), tzinfo=PARIS)
    except ValueError:
        return None
    return local.astimezone(dt.UTC)


def paris_label(when: dt.datetime) -> str:
    return when.astimezone(PARIS).strftime("%d/%m/%Y à %H:%M")


async def set_launch(guild_id: int, when: dt.datetime, by: int) -> None:
    await get_pool().execute(
        """
        INSERT INTO season_schedule (guild_id, launch_at, scheduled_by) VALUES ($1, $2, $3)
        ON CONFLICT (guild_id) DO UPDATE SET launch_at = EXCLUDED.launch_at, scheduled_by = EXCLUDED.scheduled_by
        """,
        guild_id,
        when,
        by,
    )


async def get_launch(guild_id: int) -> dt.datetime | None:
    return await get_pool().fetchval("SELECT launch_at FROM season_schedule WHERE guild_id = $1", guild_id)


async def clear_launch(guild_id: int) -> None:
    await get_pool().execute("DELETE FROM season_schedule WHERE guild_id = $1", guild_id)


async def void_open_markets(bot: Any, guild_id: int) -> int:
    """Cancel and refund every open or locked bet, with the usual DMs and staff recap."""
    count = 0
    for market in await seasons.open_markets(guild_id):
        try:
            result = await betting_service.void_market(market["id"])
            if not result.voided:
                continue
            count += 1
            await refresh_market_message(bot, market["id"])
            await dm_bettors(bot, market["id"])
            await announce_result_to_staff(bot, market["id"], settled_by="lancement de la saison")
        except Exception:
            logger.exception(f"Levels: could not cancel bet {market['id']} before the launch")
    if count:
        mark_coins_dirty(bot)
    return count

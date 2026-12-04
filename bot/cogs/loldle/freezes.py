"""Streak freezes: a shop consumable that saves a LoLdle streak on a day without a win.

Once a Paris day is over, a member who held a streak, did not win that day and owns a freeze
spends one: the day goes into `loldle_freezes`. Streaks count a frozen day like a win; nothing pays
for it, and it never enters the collection or the LoLdle board (both read `loldle_results`).
"""

from __future__ import annotations

import datetime as dt

from bot.cogs.loldle import rules, service
from bot.cogs.shop import service as shop_service
from bot.db.client import get_pool

ITEM = "streak_freeze"


def streak_to_save(days: list[rules.DayInfo], won: set[dt.date], day: dt.date) -> int:
    """The streak a freeze would save on `day` (0: nothing to save).

    Only a full day without a win breaks a streak; a day the bot was down is excused anyway."""
    if day in won:
        return 0
    up = {d.day: d.up_minutes for d in days}
    if up.get(day, 0) < rules.FULL_DAY_MINUTES:
        return 0
    # The day before is over too: a full day without a win there means the streak is already gone.
    return rules.group_streak(days, won, day - dt.timedelta(days=1))


async def _holders(guild_id: int) -> dict[int, int]:
    rows = await get_pool().fetch(
        "SELECT user_id, quantity FROM shop_inventory WHERE guild_id = $1 AND item_key = $2 AND quantity > 0",
        guild_id,
        ITEM,
    )
    return {r["user_id"]: r["quantity"] for r in rows}


class _NoFreezeLeft(Exception):
    pass


async def apply(guild_id: int, day: dt.date) -> list[tuple[int, int, int]]:
    """Spend the freezes `day` calls for. Returns (user, saved streak, freezes left). Idempotent:
    the freeze row is inserted first, so a second run for the same day finds it and spends nothing."""
    holders = await _holders(guild_id)
    if not holders:
        return []
    days = await service.all_days(guild_id)
    used: list[tuple[int, int, int]] = []
    for user_id, quantity in holders.items():
        saved = streak_to_save(days, await service.solved_days(guild_id, user_id), day)
        if saved <= 0:
            continue
        try:
            async with get_pool().acquire() as conn, conn.transaction():
                inserted = await conn.fetchval(
                    "INSERT INTO loldle_freezes (guild_id, user_id, day) VALUES ($1, $2, $3)"
                    " ON CONFLICT DO NOTHING RETURNING 1",
                    guild_id,
                    user_id,
                    day,
                )
                if inserted is None:
                    continue
                if not await shop_service.consume(conn, guild_id, user_id, ITEM):
                    raise _NoFreezeLeft  # spent elsewhere meanwhile: undo the freeze row
        except _NoFreezeLeft:
            continue
        used.append((user_id, saved, quantity - 1))
    return used

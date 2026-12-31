"""LoLdle wins pay coins once the season is open.

A win can come from Discord or from the Activity (a separate service), so payouts are not tied
to the place the win happened: a sweep pays every season win that has no `loldle_win:<day>` line
in the ledger yet. Run on each win notification and on reconnect, it is safe to run twice.
"""

from __future__ import annotations

import asyncio
import datetime as dt
from collections import defaultdict
from collections.abc import Iterable
from zoneinfo import ZoneInfo

from bot.cogs.currency import service as currency
from bot.cogs.levels import service as levels_service
from bot.db.client import get_pool

PARIS = ZoneInfo("Europe/Paris")
STREAK_BONUS = 10
STREAK_CAP = 100
_lock = asyncio.Lock()


def reward(tries: int, streak_before: int) -> int:
    base = 150 if tries <= 3 else 100 if tries <= 6 else 50
    return base + min(STREAK_BONUS * streak_before, STREAK_CAP)


def streak_before(days_won: Iterable[dt.date], day: dt.date) -> int:
    """Consecutive won days ending the day before `day`."""
    won = set(days_won)
    streak, current = 0, day - dt.timedelta(days=1)
    while current in won:
        streak += 1
        current -= dt.timedelta(days=1)
    return streak


def reason_for(day: dt.date) -> str:
    return f"loldle_win:{day.isoformat()}"


async def sweep(guild_id: int) -> list[tuple[int, int]]:
    """Pay every unpaid win since the season started. Returns [(user_id, coins)]."""
    season = await levels_service.active_season(guild_id)
    if season is None:
        return []
    # solved_at, not day: a win at 10:00 on launch day, before a launch at 20:00, is from the
    # old economy that the launch just emptied.
    start = season["started_at"]
    async with _lock:
        pool = get_pool()
        unpaid = await pool.fetch(
            """
            SELECT r.user_id, r.day, r.tries FROM loldle_results r
            WHERE r.guild_id = $1 AND r.solved_at >= $2
              AND NOT EXISTS (
                  SELECT 1 FROM currency_transactions t
                  WHERE t.user_id = r.user_id AND t.reason = 'loldle_win:' || to_char(r.day, 'YYYY-MM-DD')
              )
            ORDER BY r.day, r.user_id
            """,
            guild_id,
            start,
        )
        if not unpaid:
            return []
        won: dict[int, list[dt.date]] = defaultdict(list)
        # Frozen days keep the streak bonus going; they are no result, so they are never paid.
        for row in await pool.fetch(
            "SELECT user_id, day FROM loldle_results WHERE guild_id = $1 AND solved_at >= $2"
            " UNION SELECT user_id, day FROM loldle_freezes"
            " WHERE guild_id = $1 AND day >= ($2 AT TIME ZONE 'Europe/Paris')::date",
            guild_id,
            start,
        ):
            won[row["user_id"]].append(row["day"])
        paid: list[tuple[int, int]] = []
        for row in unpaid:
            coins = reward(row["tries"], streak_before(won[row["user_id"]], row["day"]))
            reason = reason_for(row["day"])
            async with pool.acquire() as conn:
                async with conn.transaction():
                    # Lock the wallet, then re-check: the Activity's bot process may sweep too.
                    await currency.get_balance_locked(conn, guild_id=guild_id, user_id=row["user_id"])
                    if await levels_service.already_paid(conn, row["user_id"], reason):
                        continue
                    await currency.adjust(conn, guild_id=guild_id, user_id=row["user_id"], amount=coins, reason=reason)
            paid.append((row["user_id"], coins))
        return paid

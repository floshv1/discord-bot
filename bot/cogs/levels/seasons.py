"""Seasons: launching the first one (the big reset) and closing one to open the next.

Both empty every wallet, so both refuse while a bet is open or locked: its stakes are already
debited and its payout would land after the reset, as coins from the previous season.
"""

from __future__ import annotations

import datetime as dt
from typing import Literal
from zoneinfo import ZoneInfo

import asyncpg

from bot.cogs.currency import service as currency
from bot.cogs.levels import rules
from bot.db.client import get_pool

LaunchResult = Literal["ok", "season_open", "markets_open"]
_OPEN_MARKETS = "SELECT 1 FROM betting_markets WHERE guild_id = $1 AND status IN ('open', 'locked') LIMIT 1"


async def open_markets(guild_id: int) -> list[asyncpg.Record]:
    return await get_pool().fetch(
        "SELECT id, home_name, away_name, status FROM betting_markets "
        "WHERE guild_id = $1 AND status IN ('open', 'locked') ORDER BY start_time",
        guild_id,
    )


async def _reset_balances(conn: asyncpg.Connection, guild_id: int, season: int) -> int:
    """Empty every member's wallet with one ledger line each; the house keeps its float."""
    wallets = await conn.fetch(
        "SELECT user_id, balance FROM currency_wallets "
        "WHERE guild_id = $1 AND user_id <> $2 AND balance <> 0 ORDER BY user_id FOR UPDATE",
        guild_id,
        currency.HOUSE_USER_ID,
    )
    for w in wallets:
        await currency.adjust(
            conn, guild_id=guild_id, user_id=w["user_id"], amount=-w["balance"], reason=f"season_reset:{season}"
        )
    return len(wallets)


async def launch(guild_id: int) -> LaunchResult:
    """Open season 1: every wallet and all XP back to zero. Refused if a season is open."""
    async with get_pool().acquire() as conn:
        try:
            async with conn.transaction():
                if await conn.fetchval("SELECT number FROM seasons WHERE guild_id = $1 AND ended_at IS NULL", guild_id):
                    return "season_open"
                if await conn.fetchval(_OPEN_MARKETS, guild_id):
                    return "markets_open"
                number = (
                    int(await conn.fetchval("SELECT MAX(number) FROM seasons WHERE guild_id = $1", guild_id) or 0) + 1
                )
                await _reset_balances(conn, guild_id, number)
                if number == 1:
                    await conn.execute("DELETE FROM xp_members WHERE guild_id = $1", guild_id)
                else:
                    await conn.execute("UPDATE xp_members SET season_xp = 0 WHERE guild_id = $1", guild_id)
                await conn.execute("DELETE FROM xp_voice_days WHERE guild_id = $1", guild_id)
                await conn.execute("INSERT INTO seasons (guild_id, number) VALUES ($1, $2)", guild_id, number)
        except asyncpg.UniqueViolationError:
            return "season_open"  # a second launch raced this one; the partial unique index caught it
    return "ok"


async def finish(guild_id: int) -> int | None:
    """Close the open season and open the next one. Returns the closed season's number, or None
    when there is no open season or a bet is still open."""
    async with get_pool().acquire() as conn:
        async with conn.transaction():
            season = await conn.fetchrow(
                "SELECT id, number FROM seasons WHERE guild_id = $1 AND ended_at IS NULL FOR UPDATE", guild_id
            )
            if season is None:
                return None
            if await conn.fetchval(_OPEN_MARKETS, guild_id):
                return None
            number = int(season["number"])
            ranked = await conn.fetch(
                "SELECT user_id, season_xp, RANK() OVER (ORDER BY season_xp DESC) AS rank "
                "FROM xp_members WHERE guild_id = $1 AND season_xp > 0",
                guild_id,
            )
            await conn.executemany(
                "INSERT INTO season_results (guild_id, season, user_id, level, rank, xp) "
                "VALUES ($1, $2, $3, $4, $5, $6) ON CONFLICT DO NOTHING",
                [
                    (
                        guild_id,
                        number,
                        r["user_id"],
                        rules.level_of(int(r["season_xp"])),
                        int(r["rank"]),
                        int(r["season_xp"]),
                    )
                    for r in ranked
                ],
            )
            await conn.execute("UPDATE xp_members SET season_xp = 0 WHERE guild_id = $1", guild_id)
            # Old days only: today's count still caps the full-rate voice minutes of the day.
            await conn.execute(
                "DELETE FROM xp_voice_days WHERE guild_id = $1 AND day < $2",
                guild_id,
                dt.datetime.now(ZoneInfo("Europe/Paris")).date(),
            )
            await _reset_balances(conn, guild_id, number + 1)
            await conn.execute("UPDATE seasons SET ended_at = NOW() WHERE id = $1", season["id"])
            await conn.execute("INSERT INTO seasons (guild_id, number) VALUES ($1, $2)", guild_id, number + 1)
    return number

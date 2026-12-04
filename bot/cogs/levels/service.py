"""Levels: everything that touches the database."""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from typing import Literal

import asyncpg

from bot.cogs.levels import rules
from bot.db.client import get_pool

Column = Literal["season_xp", "global_xp"]
_COLUMNS = ("season_xp", "global_xp")


@dataclass(frozen=True)
class XpChange:
    user_id: int
    old_season: int
    new_season: int
    old_global: int
    new_global: int


async def active_season(guild_id: int) -> asyncpg.Record | None:
    return await get_pool().fetchrow(
        "SELECT id, number, started_at FROM seasons WHERE guild_id = $1 AND ended_at IS NULL",
        guild_id,
    )


async def add_xp(conn: asyncpg.Connection, guild_id: int, user_id: int, amount: int) -> XpChange:
    """Add (or, for an admin, remove) XP on both counters; never below zero."""
    row = await conn.fetchrow(
        """
        WITH old AS (
            SELECT season_xp, global_xp FROM xp_members WHERE guild_id = $1 AND user_id = $2
        )
        INSERT INTO xp_members AS x (guild_id, user_id, season_xp, global_xp)
        VALUES ($1, $2, GREATEST(0, $3::bigint), GREATEST(0, $3::bigint))
        ON CONFLICT (guild_id, user_id) DO UPDATE
            SET season_xp = GREATEST(0, x.season_xp + $3::bigint),
                global_xp = GREATEST(0, x.global_xp + $3::bigint)
        RETURNING COALESCE((SELECT season_xp FROM old), 0) AS old_season, x.season_xp,
                  COALESCE((SELECT global_xp FROM old), 0) AS old_global, x.global_xp
        """,
        guild_id,
        user_id,
        amount,
    )
    return XpChange(
        user_id=user_id,
        old_season=rules.level_of(row["old_season"]),
        new_season=rules.level_of(row["season_xp"]),
        old_global=rules.level_of(row["old_global"]),
        new_global=rules.level_of(row["global_xp"]),
    )


async def mark_message_xp(conn: asyncpg.Connection, guild_id: int, user_id: int) -> bool:
    """Claim this minute's message XP. False when the member was paid less than a minute ago,
    which also holds across a restart (the in-memory cooldown is only a cheap first filter).
    A claimed minute is also a « message minute » for the achievements."""
    claimed = await conn.fetchval(
        """
        INSERT INTO xp_members AS x (guild_id, user_id, last_message_xp_at, message_minutes)
        VALUES ($1, $2, NOW(), 1)
        ON CONFLICT (guild_id, user_id) DO UPDATE
            SET last_message_xp_at = NOW(), message_minutes = x.message_minutes + 1
            WHERE x.last_message_xp_at IS NULL
               OR x.last_message_xp_at <= NOW() - make_interval(secs => $3)
        RETURNING TRUE
        """,
        guild_id,
        user_id,
        rules.MESSAGE_COOLDOWN,
    )
    return bool(claimed)


async def voice_minute(conn: asyncpg.Connection, guild_id: int, user_id: int, day: dt.date) -> int:
    """Count one more voice minute for the day; returns its index (0 for the first)."""
    after = await conn.fetchval(
        """
        INSERT INTO xp_voice_days AS v (guild_id, user_id, day, minutes) VALUES ($1, $2, $3, 1)
        ON CONFLICT (guild_id, user_id, day) DO UPDATE SET minutes = v.minutes + 1
        RETURNING v.minutes
        """,
        guild_id,
        user_id,
        day,
    )
    return int(after) - 1


async def already_paid(conn: asyncpg.Connection, user_id: int, reason: str) -> bool:
    return bool(
        await conn.fetchval(
            "SELECT 1 FROM currency_transactions WHERE reason = $1 AND user_id = $2 LIMIT 1", reason, user_id
        )
    )


async def paid_levels(conn: asyncpg.Connection, user_id: int, season: int) -> set[int]:
    """Season levels already paid to this member, read from the ledger."""
    prefix = f"level_reward:{season}:"
    rows = await conn.fetch(
        "SELECT reason FROM currency_transactions WHERE user_id = $1 AND reason LIKE $2", user_id, prefix + "%"
    )
    return {int(r["reason"][len(prefix) :]) for r in rows if r["reason"][len(prefix) :].isdigit()}


async def get_config(guild_id: int) -> asyncpg.Record | None:
    return await get_pool().fetchrow("SELECT * FROM levels_config WHERE guild_id = $1", guild_id)


def role_ids(config: asyncpg.Record | None) -> dict[int, int]:
    """{tier: role id} from the config's JSONB (asyncpg hands JSONB back as text)."""
    if not config or not config["role_ids"]:
        return {}
    raw = config["role_ids"]
    data = json.loads(raw) if isinstance(raw, str) else raw
    return {int(k): int(v) for k, v in data.items()}


async def set_config(
    guild_id: int,
    *,
    announce_channel_id: int | None,
    excluded_channel_ids: list[int],
    role_ids: dict[int, int],
    private: bool,
) -> None:
    await get_pool().execute(
        """
        INSERT INTO levels_config (guild_id, announce_channel_id, excluded_channel_ids, role_ids, private)
        VALUES ($1, $2, $3, $4::jsonb, $5)
        ON CONFLICT (guild_id) DO UPDATE SET announce_channel_id = EXCLUDED.announce_channel_id,
            excluded_channel_ids = EXCLUDED.excluded_channel_ids, role_ids = EXCLUDED.role_ids,
            private = EXCLUDED.private
        """,
        guild_id,
        announce_channel_id,
        excluded_channel_ids,
        json.dumps({str(k): v for k, v in role_ids.items()}),
        private,
    )


def _column(column: str) -> str:
    if column not in _COLUMNS:
        raise ValueError(f"unknown XP column {column!r}")
    return column


async def top(guild_id: int, column: Column, limit: int = 5) -> list[asyncpg.Record]:
    col = _column(column)
    return await get_pool().fetch(
        f"SELECT user_id, {col} AS xp FROM xp_members WHERE guild_id = $1 AND {col} > 0 "
        f"ORDER BY {col} DESC, user_id LIMIT $2",
        guild_id,
        limit,
    )


async def top_season(guild_id: int, limit: int = 5) -> list[asyncpg.Record]:
    return await top(guild_id, "season_xp", limit)


async def top_global(guild_id: int, limit: int = 5) -> list[asyncpg.Record]:
    return await top(guild_id, "global_xp", limit)


async def rank_of(guild_id: int, user_id: int, column: Column) -> tuple[int, int] | None:
    """(rank, XP) on that counter; None when the member has none."""
    col = _column(column)
    row = await get_pool().fetchrow(
        f"""
        SELECT rank, xp FROM (
            SELECT user_id, {col} AS xp, RANK() OVER (ORDER BY {col} DESC) AS rank
            FROM xp_members WHERE guild_id = $1 AND {col} > 0
        ) r WHERE user_id = $2
        """,
        guild_id,
        user_id,
    )
    return (int(row["rank"]), int(row["xp"])) if row else None


async def member_xp(guild_id: int, user_id: int) -> tuple[int, int]:
    row = await get_pool().fetchrow(
        "SELECT season_xp, global_xp FROM xp_members WHERE guild_id = $1 AND user_id = $2", guild_id, user_id
    )
    return (int(row["season_xp"]), int(row["global_xp"])) if row else (0, 0)

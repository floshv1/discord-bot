"""Achievements: the metrics they read, unlocking (paid once) and the event hook.

Every metric counts from the launch of season 1, like the rest of the grande MAJ. Other cogs call
`poke(guild_id, *user_ids)` after an event that can unlock something; it never blocks nor raises.
"""

from __future__ import annotations

import asyncio
import datetime as dt
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from contextlib import asynccontextmanager

import asyncpg
from loguru import logger

from bot.cogs.achievements.catalog import BY_KEY, Achievement, unlockable
from bot.cogs.currency import service as currency_service
from bot.cogs.levels import rules as level_rules
from bot.cogs.loldle import rules as loldle_rules
from bot.db.client import get_pool

SESSION_CAP_HOURS = 12  # as in the Wrapped: a session left open overnight is not 30 hours of voice

# Each returns (uid, value). $1 guild, $2 launch, $3 user ids (NULL: everyone).
_USERS = "($3::bigint[] IS NULL OR {col} = ANY($3::bigint[]))"
QUERIES: dict[str, str] = {
    "message_minutes": f"""
        SELECT user_id AS uid, message_minutes AS value FROM xp_members
        WHERE guild_id = $1 AND $2::timestamptz IS NOT NULL AND {_USERS.format(col="user_id")}""",
    "global_xp": f"""
        SELECT user_id AS uid, global_xp AS value FROM xp_members
        WHERE guild_id = $1 AND $2::timestamptz IS NOT NULL AND {_USERS.format(col="user_id")}""",
    "voice_hours": f"""
        SELECT user_id AS uid, SUM(EXTRACT(EPOCH FROM
            LEAST(COALESCE(ended_at, NOW()), started_at + INTERVAL '{SESSION_CAP_HOURS} hours')
            - GREATEST(started_at, $2))) / 3600.0 AS value
        FROM voice_sessions
        WHERE guild_id = $1 AND started_at + INTERVAL '{SESSION_CAP_HOURS} hours' > $2
          AND COALESCE(ended_at, NOW()) > $2 AND {_USERS.format(col="user_id")}
        GROUP BY user_id""",
    "voice_days": f"""
        SELECT user_id AS uid, COUNT(DISTINCT (started_at AT TIME ZONE 'Europe/Paris')::date) AS value
        FROM voice_sessions WHERE guild_id = $1 AND started_at >= $2 AND {_USERS.format(col="user_id")}
        GROUP BY user_id""",
    "loldle_first_try": f"""
        SELECT user_id AS uid, COUNT(*) AS value FROM loldle_results
        WHERE guild_id = $1 AND solved_at >= $2 AND tries = 1 AND {_USERS.format(col="user_id")}
        GROUP BY user_id""",
    "collection": f"""
        SELECT user_id AS uid, COUNT(*) AS value FROM loldle_collection
        WHERE guild_id = $1 AND $2::timestamptz IS NOT NULL AND {_USERS.format(col="user_id")}
        GROUP BY user_id""",
    "customs_played": f"""
        SELECT s.user_id AS uid, COUNT(DISTINCT c.id) AS value
        FROM customs c
        JOIN (SELECT custom_id, user_id FROM custom_signups UNION SELECT custom_id, user_id FROM custom_played) s
          ON s.custom_id = c.id
        WHERE c.guild_id = $1 AND c.created_at >= $2 AND c.status = 'done' AND s.user_id IS NOT NULL
          AND EXISTS (SELECT 1 FROM custom_games g WHERE g.custom_id = c.id) AND {_USERS.format(col="s.user_id")}
        GROUP BY s.user_id""",
    "customs_organised": f"""
        SELECT organiser_id AS uid, COUNT(*) AS value FROM customs c
        WHERE guild_id = $1 AND created_at >= $2 AND status = 'done'
          AND EXISTS (SELECT 1 FROM custom_games g WHERE g.custom_id = c.id) AND {_USERS.format(col="organiser_id")}
        GROUP BY organiser_id""",
    "bet_odds_4": f"""
        SELECT b.user_id AS uid, COUNT(*) AS value
        FROM betting_bets b JOIN betting_markets m ON m.id = b.market_id
        WHERE m.guild_id = $1 AND b.created_at >= $2 AND b.payout >= 4 * b.amount AND {_USERS.format(col="b.user_id")}
        GROUP BY b.user_id""",
    "bets_won": f"""
        SELECT b.user_id AS uid, COUNT(*) AS value
        FROM betting_bets b JOIN betting_markets m ON m.id = b.market_id
        WHERE m.guild_id = $1 AND b.created_at >= $2 AND b.payout > b.amount AND {_USERS.format(col="b.user_id")}
        GROUP BY b.user_id""",
    "podium_weeks": f"""
        SELECT user_id AS uid, COUNT(*) AS value FROM achievements_podium
        WHERE guild_id = $1 AND week >= ($2 AT TIME ZONE 'Europe/Paris')::date AND {_USERS.format(col="user_id")}
        GROUP BY user_id""",
    "gifted_total": f"""
        SELECT user_id AS uid, -SUM(amount) AS value FROM currency_transactions
        WHERE guild_id = $1 AND created_at >= $2 AND reason LIKE 'gift\\_out:%' AND {_USERS.format(col="user_id")}
        GROUP BY user_id""",
    "purchases": f"""
        SELECT user_id AS uid, COUNT(*) AS value FROM currency_transactions
        WHERE guild_id = $1 AND created_at >= $2 AND (reason LIKE 'shop:%' OR reason LIKE 'shop\\_gift:%')
          AND {_USERS.format(col="user_id")}
        GROUP BY user_id""",
    "night_message": f"""
        SELECT actor_id AS uid, COUNT(*) AS value FROM audit_logs
        WHERE guild_id = $1 AND event_type = 'message_sent' AND created_at >= $2
          AND EXTRACT(HOUR FROM created_at AT TIME ZONE 'Europe/Paris') IN (3, 4)
          AND actor_id IS NOT NULL AND {_USERS.format(col="actor_id")}
        GROUP BY actor_id""",
}


def best_streak(days: list[loldle_rules.DayInfo], solved: set[dt.date]) -> int:
    """Longest run of won (or frozen) days; a day the bot was down neither counts nor breaks it."""
    if not solved:
        return 0
    up = {d.day: d.up_minutes for d in days}
    best = run = 0
    day, last = min(solved), max(solved)
    while day <= last:
        if day in solved:
            run += 1
            best = max(best, run)
        elif up.get(day, 0) >= loldle_rules.FULL_DAY_MINUTES:
            run = 0
        day += dt.timedelta(days=1)
    return best


async def _launch(guild_id: int) -> dt.datetime | None:
    return await get_pool().fetchval("SELECT started_at FROM seasons WHERE guild_id = $1 AND number = 1", guild_id)


async def _streaks(guild_id: int, launch: dt.datetime, user_ids: list[int] | None) -> dict[int, int]:
    pool = get_pool()
    days = [
        loldle_rules.DayInfo(r["day"], r["up_minutes"])
        for r in await pool.fetch("SELECT day, up_minutes FROM loldle_days WHERE guild_id = $1", guild_id)
    ]
    solved: dict[int, set[dt.date]] = defaultdict(set)
    for r in await pool.fetch(
        f"""
        SELECT user_id, day FROM loldle_results WHERE guild_id = $1 AND solved_at >= $2
          AND {_USERS.format(col="user_id")}
        UNION SELECT user_id, day FROM loldle_freezes WHERE guild_id = $1
          AND day >= ($2 AT TIME ZONE 'Europe/Paris')::date AND {_USERS.format(col="user_id")}
        """,
        guild_id,
        launch,
        user_ids,
    ):
        solved[r["user_id"]].add(r["day"])
    return {uid: best_streak(days, won) for uid, won in solved.items()}


async def metrics(guild_id: int, user_ids: list[int] | None) -> dict[int, dict[str, float]]:
    """Every member's metrics (or only `user_ids`'), counted since the launch of season 1."""
    launch = await _launch(guild_id)
    if launch is None:
        return {}
    out: dict[int, dict[str, float]] = defaultdict(dict)
    pool = get_pool()
    for name, sql in QUERIES.items():
        for r in await pool.fetch(sql, guild_id, launch, user_ids):
            if r["uid"] is not None and r["value"] is not None:
                out[r["uid"]][name] = float(r["value"])
    for uid, values in out.items():
        values["global_level"] = level_rules.level_of(int(values.pop("global_xp", 0)))
    for uid, streak in (await _streaks(guild_id, launch, user_ids)).items():
        out[uid]["loldle_best_streak"] = streak
    return dict(out)


async def unlocked_keys(guild_id: int, user_id: int) -> set[str]:
    rows = await get_pool().fetch(
        "SELECT key FROM achievements WHERE guild_id = $1 AND user_id = $2", guild_id, user_id
    )
    return {r["key"] for r in rows}


async def all_unlocked(guild_id: int) -> dict[int, set[str]]:
    out: dict[int, set[str]] = defaultdict(set)
    for r in await get_pool().fetch("SELECT user_id, key FROM achievements WHERE guild_id = $1", guild_id):
        out[r["user_id"]].add(r["key"])
    return out


@asynccontextmanager
async def _transaction() -> AsyncIterator[asyncpg.Connection]:
    async with get_pool().acquire() as conn, conn.transaction():
        yield conn


async def _lock_balance(conn: asyncpg.Connection, guild_id: int, user_id: int) -> int:
    return await currency_service.get_balance_locked(conn, guild_id=guild_id, user_id=user_id)


async def _insert(conn: asyncpg.Connection, guild_id: int, user_id: int, key: str) -> bool:
    row = await conn.fetchval(
        "INSERT INTO achievements (guild_id, user_id, key) VALUES ($1, $2, $3) ON CONFLICT DO NOTHING RETURNING 1",
        guild_id,
        user_id,
        key,
    )
    return row is not None


async def unlock(guild_id: int, user_id: int, keys: Iterable[str]) -> list[Achievement]:
    """Unlock and pay. The row insert decides: a second unlock of the same key pays nothing."""
    unlocked = []
    for key in keys:
        achievement = BY_KEY.get(key)
        if achievement is None:
            continue
        async with _transaction() as conn:
            await _lock_balance(conn, guild_id, user_id)
            if not await _insert(conn, guild_id, user_id, key):
                continue
            await currency_service.adjust(
                conn, guild_id=guild_id, user_id=user_id, amount=achievement.coins, reason=f"achievement:{key}"
            )
        unlocked.append(achievement)
    return unlocked


async def check(guild_id: int, user_id: int) -> list[Achievement]:
    values = (await metrics(guild_id, [user_id])).get(user_id, {})
    return await unlock(guild_id, user_id, unlockable(values, await unlocked_keys(guild_id, user_id)))


async def record_podium(guild_id: int, week: dt.date, afk_channel_id: int | None) -> list[int]:
    """Note the voice top 3 of the Paris week starting on Monday `week` (« Podium »). Idempotent."""
    rows = await get_pool().fetch(
        f"""
        WITH bounds AS (
            SELECT ($2::date)::timestamp AT TIME ZONE 'Europe/Paris' AS st,
                   ($2::date + 7)::timestamp AT TIME ZONE 'Europe/Paris' AS en
        )
        SELECT v.user_id, SUM(EXTRACT(EPOCH FROM
                   LEAST(COALESCE(v.ended_at, NOW()), v.started_at + INTERVAL '{SESSION_CAP_HOURS} hours', b.en)
                   - GREATEST(v.started_at, b.st))) AS seconds
        FROM voice_sessions v, bounds b
        WHERE v.guild_id = $1 AND v.channel_id <> $3 AND v.started_at < b.en
          AND COALESCE(v.ended_at, NOW()) > b.st
        GROUP BY v.user_id HAVING SUM(EXTRACT(EPOCH FROM
                   LEAST(COALESCE(v.ended_at, NOW()), v.started_at + INTERVAL '{SESSION_CAP_HOURS} hours', b.en)
                   - GREATEST(v.started_at, b.st))) > 0
        ORDER BY seconds DESC, v.user_id LIMIT 3
        """,
        guild_id,
        week,
        afk_channel_id or 0,
    )
    top = [r["user_id"] for r in rows]
    await get_pool().executemany(
        "INSERT INTO achievements_podium (guild_id, week, user_id) VALUES ($1, $2, $3) ON CONFLICT DO NOTHING",
        [(guild_id, week, uid) for uid in top],
    )
    return top


async def season_badges(guild_id: int, user_id: int) -> list[int]:
    """Seasons the member finished with a level: each gives a souvenir badge."""
    rows = await get_pool().fetch(
        "SELECT season FROM season_results WHERE guild_id = $1 AND user_id = $2 ORDER BY season",
        guild_id,
        user_id,
    )
    return [r["season"] for r in rows]


# --- the event hook ------------------------------------------------------------------------------

Runner = Callable[[int, int], Awaitable[object]]
_runner: Runner | None = None
_tasks: set[asyncio.Task] = set()


def set_runner(runner: Runner | None) -> None:
    """The achievements cog registers its check here; without it, `poke` does nothing."""
    global _runner
    _runner = runner


async def _run(runner: Runner, guild_id: int, user_id: int) -> None:
    try:
        await runner(guild_id, user_id)
    except Exception:
        logger.exception(f"Achievements: check failed for {user_id}")


def poke(guild_id: int, *user_ids: int) -> None:
    """Check these members' achievements in the background. Never blocks, never raises."""
    runner = _runner
    if runner is None:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    for user_id in dict.fromkeys(user_ids):
        if user_id == currency_service.HOUSE_USER_ID:  # the bank's wallet unlocks nothing
            continue
        task = loop.create_task(_run(runner, guild_id, user_id))
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)

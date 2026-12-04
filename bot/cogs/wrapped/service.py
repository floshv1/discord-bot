"""Wrapped data: a handful of `GROUP BY user` queries over the year, assembled once into a snapshot.

Every query takes ($1 guild_id, $2 period start, $3 period end). They scan the whole year, so they
run with their own timeout: the pool cuts at 15 s (`bot.db.client.COMMAND_TIMEOUT`).
"""

from __future__ import annotations

import datetime as dt
import json
from collections import Counter, defaultdict

import asyncpg

from bot.cogs.wrapped import rules
from bot.db.client import get_pool

QUERY_TIMEOUT = 120.0
HOUSE_USER_ID = 0
TOP_TRACKS = 3

_SESSIONS = f"""
    WITH s AS (
        SELECT user_id, channel_id,
               GREATEST(started_at, $2) AS st,
               LEAST(COALESCE(ended_at, $3), started_at + INTERVAL '{rules.SESSION_CAP_HOURS} hours', $3) AS en
        FROM voice_sessions
        WHERE guild_id = $1 AND started_at < $3 AND COALESCE(ended_at, $3) > $2
    )
"""

QUERIES: dict[str, str] = {
    "messages": """
        SELECT actor_id AS uid, COUNT(*) AS n,
               COUNT(*) FILTER (WHERE EXTRACT(HOUR FROM created_at AT TIME ZONE 'Europe/Paris') < 5) AS night
        FROM audit_logs
        WHERE guild_id = $1 AND event_type = 'message_sent' AND created_at >= $2 AND created_at < $3
          AND actor_id IS NOT NULL
        GROUP BY actor_id
    """,
    "channels": """
        SELECT DISTINCT ON (actor_id) actor_id AS uid, channel_id, COUNT(*) AS n
        FROM audit_logs
        WHERE guild_id = $1 AND event_type = 'message_sent' AND created_at >= $2 AND created_at < $3
          AND actor_id IS NOT NULL AND channel_id IS NOT NULL
        GROUP BY actor_id, channel_id
        ORDER BY actor_id, n DESC
    """,
    "hours": """
        SELECT DISTINCT ON (actor_id) actor_id AS uid,
               EXTRACT(HOUR FROM created_at AT TIME ZONE 'Europe/Paris')::int AS hour, COUNT(*) AS n
        FROM audit_logs
        WHERE guild_id = $1 AND event_type = 'message_sent' AND created_at >= $2 AND created_at < $3
          AND actor_id IS NOT NULL
        GROUP BY actor_id, hour
        ORDER BY actor_id, n DESC
    """,
    "voice": _SESSIONS
    + """
        SELECT user_id AS uid,
               SUM(EXTRACT(EPOCH FROM en - st)) AS total,
               MAX(EXTRACT(EPOCH FROM en - st)) AS longest
        FROM s WHERE en > st
        GROUP BY user_id
    """,
    "messages_monthly": """
        SELECT actor_id AS uid, EXTRACT(MONTH FROM created_at AT TIME ZONE 'Europe/Paris')::int AS month,
               COUNT(*) AS n
        FROM audit_logs
        WHERE guild_id = $1 AND event_type = 'message_sent' AND created_at >= $2 AND created_at < $3
          AND actor_id IS NOT NULL
        GROUP BY actor_id, month
    """,
    # A session counts for the month it started in: capped at 12 h, it spills over by a night at most.
    "voice_monthly": _SESSIONS
    + """
        SELECT user_id AS uid, EXTRACT(MONTH FROM st AT TIME ZONE 'Europe/Paris')::int AS month,
               SUM(EXTRACT(EPOCH FROM en - st)) AS total
        FROM s WHERE en > st
        GROUP BY user_id, month
    """,
    "buddy": _SESSIONS
    + """
        SELECT a.user_id AS uid, b.user_id AS other,
               SUM(EXTRACT(EPOCH FROM LEAST(a.en, b.en) - GREATEST(a.st, b.st))) AS seconds
        FROM s a JOIN s b
          ON a.channel_id = b.channel_id AND a.user_id <> b.user_id AND a.st < b.en AND b.st < a.en
        GROUP BY a.user_id, b.user_id
    """,
    "tracks": """
        SELECT requester_id AS uid, track_title AS title, track_author AS author, COUNT(*) AS n
        FROM music_history
        WHERE guild_id = $1 AND played_at >= $2 AND played_at < $3 AND requester_id IS NOT NULL
        GROUP BY requester_id, track_title, track_author
    """,
    "coins": """
        SELECT user_id AS uid, MAX(balance_after) AS max_balance,
               COUNT(*) FILTER (WHERE reason = 'claim') AS claims
        FROM currency_transactions
        WHERE guild_id = $1 AND created_at >= $2 AND created_at < $3
        GROUP BY user_id
    """,
    "bets": """
        SELECT b.user_id AS uid, COUNT(*) AS n,
               MAX(b.payout - b.amount) FILTER (WHERE b.payout IS NOT NULL) AS best,
               MIN(b.payout - b.amount) FILTER (WHERE b.payout IS NOT NULL) AS worst,
               SUM(b.payout - b.amount) FILTER (WHERE b.payout IS NOT NULL) AS net
        FROM betting_bets b JOIN betting_markets m ON m.id = b.market_id
        WHERE m.guild_id = $1 AND b.created_at >= $2 AND b.created_at < $3
        GROUP BY b.user_id
    """,
    "loldle": """
        SELECT user_id AS uid, day, tries
        FROM loldle_results
        WHERE guild_id = $1 AND solved_at >= $2 AND solved_at < $3
    """,
    "customs_played": """
        SELECT s.user_id AS uid, COUNT(DISTINCT c.id) AS n
        FROM custom_signups s JOIN customs c ON c.id = s.custom_id
        WHERE c.guild_id = $1 AND c.status = 'done' AND c.created_at >= $2 AND c.created_at < $3
          AND s.user_id IS NOT NULL
        GROUP BY s.user_id
    """,
    "customs_organised": """
        SELECT organiser_id AS uid, COUNT(*) AS n
        FROM customs
        WHERE guild_id = $1 AND status = 'done' AND created_at >= $2 AND created_at < $3
        GROUP BY organiser_id
    """,
    "server_track": """
        SELECT track_title AS title, track_author AS author, COUNT(*) AS n
        FROM music_history
        WHERE guild_id = $1 AND played_at >= $2 AND played_at < $3
        GROUP BY track_title, track_author
        ORDER BY n DESC LIMIT 1
    """,
    "busiest_day": """
        SELECT (created_at AT TIME ZONE 'Europe/Paris')::date AS day, COUNT(*) AS n
        FROM audit_logs
        WHERE guild_id = $1 AND event_type = 'message_sent' AND created_at >= $2 AND created_at < $3
        GROUP BY day ORDER BY n DESC LIMIT 1
    """,
    "server_channel": """
        SELECT channel_id, COUNT(*) AS n
        FROM audit_logs
        WHERE guild_id = $1 AND event_type = 'message_sent' AND created_at >= $2 AND created_at < $3
          AND channel_id IS NOT NULL
        GROUP BY channel_id ORDER BY n DESC LIMIT 1
    """,
}


def _int(value) -> int:
    return int(value or 0)


def assemble(rows: dict[str, list[dict]], members: set[int]) -> dict[int, dict]:
    """Raw per-member stats from the query rows. Pure: the tests feed it dicts."""
    stats: dict[int, dict] = defaultdict(dict)

    def keep(uid) -> bool:
        return uid is not None and uid != HOUSE_USER_ID and uid in members

    for r in rows["messages"]:
        if keep(r["uid"]):
            n = _int(r["n"])
            stats[r["uid"]].update(messages=n, night_share=(_int(r["night"]) / n) if n else 0.0)
    for r in rows["channels"]:
        if keep(r["uid"]):
            stats[r["uid"]]["top_channel_id"] = r["channel_id"]
    for r in rows["hours"]:
        if keep(r["uid"]):
            stats[r["uid"]]["peak_hour"] = _int(r["hour"])
    for r in rows["voice"]:
        if keep(r["uid"]):
            stats[r["uid"]].update(voice_seconds=_int(r["total"]), longest_session_seconds=_int(r["longest"]))
    # Every pair comes back: the longest partner may have left, and the next one must win then.
    for r in rows["buddy"]:
        if keep(r["uid"]) and keep(r["other"]) and _int(r["seconds"]) > stats[r["uid"]].get("buddy_seconds", 0):
            stats[r["uid"]].update(buddy_id=r["other"], buddy_seconds=_int(r["seconds"]))

    # Twelve slots, January first: the card draws one bar per month.
    for key, column, field in (
        ("messages_monthly", "n", "monthly_messages"),
        ("voice_monthly", "total", "monthly_voice"),
    ):
        for r in rows.get(key, []):
            month = _int(r["month"])
            if keep(r["uid"]) and 1 <= month <= 12:
                stats[r["uid"]].setdefault(field, [0] * 12)[month - 1] += _int(r[column])

    per_user_tracks: dict[int, list[dict]] = defaultdict(list)
    for r in rows["tracks"]:
        if keep(r["uid"]):
            per_user_tracks[r["uid"]].append(r)
    for uid, tracks in per_user_tracks.items():
        ordered = sorted(tracks, key=lambda t: (-_int(t["n"]), t["title"]))
        artists: Counter[str] = Counter()
        for t in tracks:
            if t["author"]:
                artists[t["author"]] += _int(t["n"])
        stats[uid].update(
            tracks=sum(_int(t["n"]) for t in tracks),
            top_tracks=[[t["title"], t["author"], _int(t["n"])] for t in ordered[:TOP_TRACKS]],
            top_artist=artists.most_common(1)[0][0] if artists else None,
        )

    for r in rows["coins"]:
        if keep(r["uid"]):
            stats[r["uid"]].update(max_balance=_int(r["max_balance"]), claims=_int(r["claims"]))
    for r in rows["bets"]:
        if keep(r["uid"]):
            stats[r["uid"]].update(
                bets=_int(r["n"]), best_win=_int(r["best"]), worst_loss=_int(r["worst"]), net_bets=_int(r["net"])
            )

    loldle: dict[int, list[dict]] = defaultdict(list)
    for r in rows["loldle"]:
        if keep(r["uid"]):
            loldle[r["uid"]].append(r)
    for uid, results in loldle.items():
        stats[uid].update(
            loldle_wins=len(results),
            loldle_best_streak=rules.best_streak([r["day"] for r in results]),
            loldle_avg_tries=sum(_int(r["tries"]) for r in results) / len(results),
        )

    for key in ("customs_played", "customs_organised"):
        for r in rows[key]:
            if keep(r["uid"]):
                stats[r["uid"]][key] = _int(r["n"])

    return {uid: s for uid, s in stats.items() if rules.has_data(s)}


PODIUMS = ("voice_seconds", "messages", "loldle_wins")
TOP_PEOPLE = 10  # the public « most active » chart: long enough to share, short enough that nobody is last
TOP_PEOPLE_METRICS = ("voice_seconds", "messages")
TOTALS = ("messages", "voice_seconds", "tracks", "bets", "loldle_wins")


def summarise(rows: dict[str, list[dict]], stats: dict[int, dict]) -> dict:
    """The server recap. Only categories already public elsewhere get a podium."""
    totals = {k: sum(_int(s.get(k)) for s in stats.values()) for k in TOTALS}
    podiums = {}
    for key in PODIUMS:
        ranked = sorted(
            ((uid, _int(s.get(key))) for uid, s in stats.items() if _int(s.get(key)) > 0), key=lambda p: -p[1]
        )
        podiums[key] = [[uid, v] for uid, v in ranked[:3]]
    top_people = {}
    for key in TOP_PEOPLE_METRICS:
        ranked = sorted(
            ((uid, _int(s.get(key))) for uid, s in stats.items() if _int(s.get(key)) > 0), key=lambda p: -p[1]
        )
        top_people[key] = [[uid, v] for uid, v in ranked[:TOP_PEOPLE]]
    monthly = {
        field: [sum(_int((s.get(field) or [0] * 12)[i]) for s in stats.values()) for i in range(12)]
        for field in ("monthly_messages", "monthly_voice")
    }
    track = rows["server_track"][0] if rows["server_track"] else None
    day = rows["busiest_day"][0] if rows["busiest_day"] else None
    channel = rows["server_channel"][0] if rows["server_channel"] else None
    return {
        "members": len(stats),
        "totals": totals,
        "podiums": podiums,
        "top_people": top_people,
        **monthly,
        "top_track": [track["title"], track["author"], _int(track["n"])] if track else None,
        "busiest_day": day["day"].isoformat() if day else None,
        "busiest_day_messages": _int(day["n"]) if day else 0,
        "top_channel_id": channel["channel_id"] if channel else None,
    }


async def compute_all(
    guild_id: int, start: dt.datetime, end: dt.datetime, members: set[int]
) -> tuple[dict[int, dict], dict]:
    """Final stats per member (ranks, title of the year) and the server summary."""
    pool = get_pool()
    rows: dict[str, list[dict]] = {}
    for name, sql in QUERIES.items():
        records = await pool.fetch(sql, guild_id, start, end, timeout=QUERY_TIMEOUT)
        rows[name] = [dict(r) for r in records]
    stats = rules.finalize(assemble(rows, members))
    return stats, summarise(rows, stats)


async def save_snapshot(
    guild_id: int, year: int, period_end: dt.datetime, stats: dict[int, dict], summary: dict
) -> None:
    """Replace the whole year at once: a reader never sees half of a recompute."""
    async with get_pool().acquire() as conn, conn.transaction():
        await conn.execute("DELETE FROM wrapped_stats WHERE guild_id = $1 AND year = $2", guild_id, year)
        await conn.executemany(
            "INSERT INTO wrapped_stats (guild_id, year, user_id, stats) VALUES ($1, $2, $3, $4::jsonb)",
            [(guild_id, year, uid, json.dumps(s)) for uid, s in stats.items()],
        )
        await conn.execute(
            """
            INSERT INTO wrapped_runs (guild_id, year, period_end, computed_at, summary)
            VALUES ($1, $2, $3, NOW(), $4::jsonb)
            ON CONFLICT (guild_id, year) DO UPDATE
              SET computed_at = NOW(), summary = EXCLUDED.summary
            """,
            guild_id,
            year,
            period_end,
            json.dumps(summary),
        )


async def load_stats(guild_id: int, year: int, user_id: int) -> dict | None:
    raw = await get_pool().fetchval(
        "SELECT stats FROM wrapped_stats WHERE guild_id = $1 AND year = $2 AND user_id = $3", guild_id, year, user_id
    )
    return _json(raw)


async def get_run(guild_id: int, year: int) -> asyncpg.Record | None:
    return await get_pool().fetchrow("SELECT * FROM wrapped_runs WHERE guild_id = $1 AND year = $2", guild_id, year)


async def set_recap(guild_id: int, year: int, channel_id: int, message_id: int) -> None:
    await get_pool().execute(
        "UPDATE wrapped_runs SET recap_channel_id = $3, recap_message_id = $4 WHERE guild_id = $1 AND year = $2",
        guild_id,
        year,
        channel_id,
        message_id,
    )


def _json(raw) -> dict | None:
    """asyncpg returns JSONB as text unless a codec is set; the bot sets none."""
    if raw is None:
        return None
    return json.loads(raw) if isinstance(raw, str) else dict(raw)


def summary_of(run: asyncpg.Record) -> dict:
    return _json(run["summary"]) or {}

"""Customs persistence. Every race that matters is settled by the database:

- one open custom per guild → a partial unique index, mapped to `AlreadyOpen`;
- two simultaneous signups → signup order (`created_at`, `id`) decides who is 10th;
- the 10th vote, the winner of a game, the reminder, closing → one conditional
  `UPDATE … WHERE <still in the old state> … RETURNING`, and the loser stands down.
"""

from __future__ import annotations

import datetime as dt
import json

import asyncpg

from bot.db.client import get_pool

OPEN = "('signup', 'teams')"


class AlreadyOpen(Exception):
    def __init__(self, custom_id: int) -> None:
        super().__init__(f"custom {custom_id} already open")
        self.custom_id = custom_id


# --- config ---------------------------------------------------------------


async def get_config(guild_id: int) -> asyncpg.Record | None:
    return await get_pool().fetchrow("SELECT channel_id, role_id FROM customs_config WHERE guild_id = $1", guild_id)


async def set_config(guild_id: int, channel_id: int, role_id: int | None) -> None:
    await get_pool().execute(
        """
        INSERT INTO customs_config (guild_id, channel_id, role_id) VALUES ($1, $2, $3)
        ON CONFLICT (guild_id) DO UPDATE SET channel_id = $2, role_id = $3
        """,
        guild_id,
        channel_id,
        role_id,
    )


# --- the custom itself ----------------------------------------------------


async def create_custom(
    guild_id: int, organiser_id: int, channel_id: int, mode: str, start_at: dt.datetime | None, slots: list[dt.datetime]
) -> int:
    pool = get_pool()
    try:
        async with pool.acquire() as conn, conn.transaction():
            cid = await conn.fetchval(
                """
                INSERT INTO customs (guild_id, organiser_id, channel_id, mode, start_at)
                VALUES ($1, $2, $3, $4, $5) RETURNING id
                """,
                guild_id,
                organiser_id,
                channel_id,
                mode,
                start_at,
            )
            for slot in slots:
                await conn.execute("INSERT INTO custom_slots (custom_id, slot_at) VALUES ($1, $2)", cid, slot)
            return cid
    except asyncpg.UniqueViolationError:
        existing = await pool.fetchval(f"SELECT id FROM customs WHERE guild_id = $1 AND status IN {OPEN}", guild_id)
        raise AlreadyOpen(existing) from None


async def set_message(custom_id: int, message_id: int) -> None:
    await get_pool().execute("UPDATE customs SET message_id = $2 WHERE id = $1", custom_id, message_id)


async def set_thread(custom_id: int, thread_id: int, members: list[int]) -> None:
    """The players' private thread, and who the bot has put in it."""
    await get_pool().execute(
        "UPDATE customs SET thread_id = $2, thread_members = $3::bigint[] WHERE id = $1", custom_id, thread_id, members
    )


async def get(custom_id: int) -> asyncpg.Record | None:
    return await get_pool().fetchrow("SELECT * FROM customs WHERE id = $1", custom_id)


async def get_open(guild_id: int) -> asyncpg.Record | None:
    return await get_pool().fetchrow(f"SELECT * FROM customs WHERE guild_id = $1 AND status IN {OPEN}", guild_id)


async def latest_id(guild_id: int) -> int | None:
    return await get_pool().fetchval("SELECT id FROM customs WHERE guild_id = $1 ORDER BY id DESC LIMIT 1", guild_id)


async def set_action(custom_id: int, text: str) -> None:
    """What the card shows as the last thing done, now that every player can act."""
    await get_pool().execute("UPDATE customs SET last_action = $2 WHERE id = $1", custom_id, text)


async def end(custom_id: int, status: str) -> bool:
    """`done` or `cancelled`. False when it was already closed (a second click, the ticker)."""
    row = await get_pool().fetchval(
        f"UPDATE customs SET status = $2 WHERE id = $1 AND status IN {OPEN} RETURNING id", custom_id, status
    )
    return row is not None


# --- signups --------------------------------------------------------------


async def signups(custom_id: int) -> list[asyncpg.Record]:
    return await get_pool().fetch(
        "SELECT id, user_id, person_id FROM custom_signups WHERE custom_id = $1 ORDER BY created_at, id", custom_id
    )


async def add_signup(custom_id: int, user_id: int | None, person_id: int) -> bool:
    """False when that member (or that player) is already signed up."""
    try:
        if user_id is not None:  # added earlier as a guest: the seat becomes theirs, with its rank
            claimed = await get_pool().fetchval(
                """
                UPDATE custom_signups SET user_id = $2
                WHERE custom_id = $1 AND person_id = $3 AND user_id IS NULL RETURNING id
                """,
                custom_id,
                user_id,
                person_id,
            )
            if claimed is not None:
                return True
        await get_pool().execute(
            "INSERT INTO custom_signups (custom_id, user_id, person_id) VALUES ($1, $2, $3)",
            custom_id,
            user_id,
            person_id,
        )
    except asyncpg.UniqueViolationError:
        return False
    return True


async def remove_signup(custom_id: int, user_id: int) -> bool:
    row = await get_pool().fetchval(
        "DELETE FROM custom_signups WHERE custom_id = $1 AND user_id = $2 RETURNING id", custom_id, user_id
    )
    return row is not None


# --- slot vote ------------------------------------------------------------


async def slots(custom_id: int) -> list[dt.datetime]:
    rows = await get_pool().fetch("SELECT slot_at FROM custom_slots WHERE custom_id = $1 ORDER BY slot_at", custom_id)
    return [r["slot_at"] for r in rows]


async def toggle_vote(custom_id: int, slot_at: dt.datetime, user_id: int) -> bool:
    """True = the vote is now cast, False = it was removed."""
    pool = get_pool()
    removed = await pool.fetchval(
        "DELETE FROM custom_votes WHERE custom_id = $1 AND slot_at = $2 AND user_id = $3 RETURNING user_id",
        custom_id,
        slot_at,
        user_id,
    )
    if removed is not None:
        return False
    await pool.execute(
        "INSERT INTO custom_votes (custom_id, slot_at, user_id) VALUES ($1, $2, $3) ON CONFLICT DO NOTHING",
        custom_id,
        slot_at,
        user_id,
    )
    await pool.execute("DELETE FROM custom_unavailable WHERE custom_id = $1 AND user_id = $2", custom_id, user_id)
    return True


async def remove_votes(custom_id: int, user_id: int) -> None:
    await get_pool().execute("DELETE FROM custom_votes WHERE custom_id = $1 AND user_id = $2", custom_id, user_id)


async def votes(custom_id: int) -> dict[dt.datetime, list[int]]:
    rows = await get_pool().fetch(
        "SELECT slot_at, user_id FROM custom_votes WHERE custom_id = $1 ORDER BY voted_at", custom_id
    )
    out: dict[dt.datetime, list[int]] = {}
    for r in rows:
        out.setdefault(r["slot_at"], []).append(r["user_id"])
    return out


async def claim_vote_win(custom_id: int, slot_at: dt.datetime, persons_by_user: dict[int, int]) -> bool:
    """Turn a vote card into a fixed-time one for `slot_at`, signing up that slot's voters.

    The claim is the first statement: two 10th votes landing together both see ten, only one
    gets the row back, and the loser signs nobody up.
    """
    async with get_pool().acquire() as conn, conn.transaction():
        won = await conn.fetchval(
            """
            UPDATE customs SET mode = 'fixed', start_at = $2
            WHERE id = $1 AND mode = 'vote' AND status = 'signup'
            RETURNING id
            """,
            custom_id,
            slot_at,
        )
        if won is None:
            return False
        voters = await conn.fetch(
            "SELECT user_id FROM custom_votes WHERE custom_id = $1 AND slot_at = $2 ORDER BY voted_at",
            custom_id,
            slot_at,
        )
        for v in voters:
            person = persons_by_user.get(v["user_id"])
            if person is not None:
                await conn.execute(
                    """
                    INSERT INTO custom_signups (custom_id, user_id, person_id) VALUES ($1, $2, $3)
                    ON CONFLICT DO NOTHING
                    """,
                    custom_id,
                    v["user_id"],
                    person,
                )
        return True


async def set_unavailable(custom_id: int, user_id: int) -> bool:
    """« Pas dispo »: True = said (their votes go), False = taken back."""
    async with get_pool().acquire() as conn, conn.transaction():
        removed = await conn.fetchval(
            "DELETE FROM custom_unavailable WHERE custom_id = $1 AND user_id = $2 RETURNING user_id",
            custom_id,
            user_id,
        )
        if removed is not None:
            return False
        await conn.execute("DELETE FROM custom_votes WHERE custom_id = $1 AND user_id = $2", custom_id, user_id)
        await conn.execute(
            "INSERT INTO custom_unavailable (custom_id, user_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
            custom_id,
            user_id,
        )
        return True


async def unavailable(custom_id: int) -> list[int]:
    rows = await get_pool().fetch(
        "SELECT user_id FROM custom_unavailable WHERE custom_id = $1 ORDER BY said_at", custom_id
    )
    return [r["user_id"] for r in rows]


# --- captains' draft ------------------------------------------------------


async def start_draft(custom_id: int, draft: dict) -> bool:
    row = await get_pool().fetchval(
        f"""
        UPDATE customs SET draft = $2::jsonb
        WHERE id = $1 AND draft IS NULL AND status IN {OPEN} RETURNING id
        """,
        custom_id,
        json.dumps(draft),
    )
    return row is not None


async def save_draft(custom_id: int, old: dict, new: dict | None) -> bool:
    """Replace the draft only if it is still `old`: two picks at once, the second is told. None ends it."""
    row = await get_pool().fetchval(
        f"""
        UPDATE customs SET draft = $3::jsonb
        WHERE id = $1 AND draft = $2::jsonb AND status IN {OPEN} RETURNING id
        """,
        custom_id,
        json.dumps(old),
        json.dumps(new) if new is not None else None,
    )
    return row is not None


# --- games of the evening -------------------------------------------------


async def games(custom_id: int) -> list[asyncpg.Record]:
    return await get_pool().fetch("SELECT * FROM custom_games WHERE custom_id = $1 ORDER BY number", custom_id)


async def _lock(conn, custom_id: int, draft: dict | None) -> bool:
    """Hold the custom's row, so changes to its game run one after the other. False when it is closed or its
    draft is not `draft`: nothing else may touch the players while captains pick."""
    row = await conn.fetchval(
        f"""
        SELECT id FROM customs
        WHERE id = $1 AND status IN {OPEN} AND draft IS NOT DISTINCT FROM $2::jsonb FOR UPDATE
        """,
        custom_id,
        json.dumps(draft) if draft is not None else None,
    )
    return row is not None


async def add_game(
    custom_id: int, teams: dict, fmt: str = "balanced", series: int | None = None, *, draft: dict | None = None
) -> int | None:
    """Start the next game of the evening (status → teams). Returns its number, or None when a
    game is still undecided — a double click on Générer / Partie suivante must not open two.
    `series` is the one a rematch continues; any other game starts its own. `draft` is the finished one it
    comes from, cleared in the same transaction."""
    try:
        async with get_pool().acquire() as conn, conn.transaction():
            if not await _lock(conn, custom_id, draft):
                return None
            number = await conn.fetchval(
                """
                INSERT INTO custom_games (custom_id, number, teams, format, series)
                SELECT $1, n.next, $2::jsonb, $3, COALESCE($4::int, n.next)
                FROM (SELECT COALESCE(MAX(number), 0) + 1 AS next FROM custom_games WHERE custom_id = $1) n
                WHERE NOT EXISTS (SELECT 1 FROM custom_games WHERE custom_id = $1 AND winner IS NULL)
                RETURNING number
                """,
                custom_id,
                json.dumps(teams),
                fmt,
                series,
            )
            if number is not None:
                await conn.execute("UPDATE customs SET status = 'teams', draft = NULL WHERE id = $1", custom_id)
            return number
    except asyncpg.UniqueViolationError:  # two first games inserted at once: the PK settles it
        return None


async def set_game_teams(
    custom_id: int,
    number: int,
    teams: dict,
    *,
    expected: dict | None = None,
    fmt: str | None = None,
    series: int | None = None,
    draft: dict | None = None,
) -> bool:
    """Regenerate/swap: only while that game has no winner yet and, with `expected`, while its teams are
    still those — a picker left open must not undo what someone else did meanwhile."""
    async with get_pool().acquire() as conn, conn.transaction():
        if not await _lock(conn, custom_id, draft):
            return False
        row = await conn.fetchval(
            """
            UPDATE custom_games
            SET teams = $3::jsonb, format = COALESCE($5, format), series = COALESCE($6::int, series)
            WHERE custom_id = $1 AND number = $2 AND winner IS NULL AND ($4::jsonb IS NULL OR teams = $4::jsonb)
            RETURNING number
            """,
            custom_id,
            number,
            json.dumps(teams),
            json.dumps(expected) if expected is not None else None,
            fmt,
            series,
        )
        if row is not None and draft is not None:
            await conn.execute("UPDATE customs SET draft = NULL WHERE id = $1", custom_id)
        return row is not None


class _TooLate(Exception):
    """Rolls the replacement back."""


async def replace_signup(
    custom_id: int,
    out: int,
    into: int,
    user_id: int | None,
    *,
    number: int | None = None,
    expected: dict | None = None,
    teams: dict | None = None,
) -> bool:
    """`into` takes the signup row of `out`, so also its rank: a 12th signup who comes in stays among the
    ten. With `number`, the undecided game's teams change in the same transaction. False = too late."""
    try:
        async with get_pool().acquire() as conn, conn.transaction():
            if not await _lock(conn, custom_id, None):
                raise _TooLate
            if number is not None:
                game = await conn.fetchval(
                    """
                    UPDATE custom_games SET teams = $3::jsonb
                    WHERE custom_id = $1 AND number = $2 AND winner IS NULL AND teams = $4::jsonb RETURNING number
                    """,
                    custom_id,
                    number,
                    json.dumps(teams),
                    json.dumps(expected),
                )
                if game is None:
                    raise _TooLate
            # Not the row of `out`: a member replacing the wrong player they were linked to is on both sides.
            await conn.execute(
                """
                DELETE FROM custom_signups
                WHERE custom_id = $1 AND person_id <> $4 AND (person_id = $2 OR user_id = $3)
                """,
                custom_id,
                into,
                user_id,
                out,
            )
            seat = await conn.fetchval(
                """
                UPDATE custom_signups SET person_id = $3, user_id = $4
                WHERE custom_id = $1 AND person_id = $2 RETURNING id
                """,
                custom_id,
                out,
                into,
                user_id,
            )
            if seat is None:
                if number is None:
                    raise _TooLate
                # `out` plays this game but withdrew: there is no seat to take, `into` signs up.
                await conn.execute(
                    "INSERT INTO custom_signups (custom_id, user_id, person_id) VALUES ($1, $2, $3)",
                    custom_id,
                    user_id,
                    into,
                )
    except _TooLate:
        return False
    return True


async def claim_winner(custom_id: int, number: int, winner: str) -> str | dict | None:
    """The teams that won or lost (what lol-amis must receive), or None when the game was already decided.
    The members who played it are noted: a signup row goes away when its player is replaced or leaves."""
    return await get_pool().fetchval(
        """
        WITH decided AS (
            UPDATE custom_games SET winner = $3
            WHERE custom_id = $1 AND number = $2 AND winner IS NULL RETURNING teams
        ), played AS (
            INSERT INTO custom_played (custom_id, user_id)
            SELECT s.custom_id, s.user_id
            FROM decided d
            CROSS JOIN LATERAL jsonb_array_elements((d.teams -> 'blue') || (d.teams -> 'red')) slot
            JOIN custom_signups s ON s.custom_id = $1 AND s.person_id = (slot ->> 'person_id')::int
            WHERE s.user_id IS NOT NULL
            ON CONFLICT DO NOTHING
        )
        SELECT teams FROM decided
        """,
        custom_id,
        number,
        winner,
    )


async def flip_winner(custom_id: int, number: int, winner: str) -> bool:
    """Fix a wrong click. `winner` is the one wanted, so a second click changes nothing; the last game only."""
    row = await get_pool().fetchval(
        """
        UPDATE custom_games SET winner = $3
        WHERE custom_id = $1 AND number = $2 AND winner IS NOT NULL AND winner <> $3
          AND NOT EXISTS (SELECT 1 FROM custom_games WHERE custom_id = $1 AND number > $2)
        RETURNING number
        """,
        custom_id,
        number,
        winner,
    )
    return row is not None


async def correct_winner(custom_id: int, number: int, winner: str) -> asyncpg.Record | None:
    return await get_pool().fetchrow(
        """
        UPDATE custom_games SET winner = $3
        WHERE custom_id = $1 AND number = $2 AND winner IS NOT NULL RETURNING *
        """,
        custom_id,
        number,
        winner,
    )


async def set_lolamis_game_id(custom_id: int, number: int, game_id: int) -> None:
    await get_pool().execute(
        "UPDATE custom_games SET lolamis_game_id = $3 WHERE custom_id = $1 AND number = $2", custom_id, number, game_id
    )


# --- ticker ---------------------------------------------------------------


async def claim_reminders(now: dt.datetime) -> list[asyncpg.Record]:
    """Customs starting within 15 min, stamped in the same UPDATE so a restart can't re-ping.

    `$1::timestamptz` is not decoration: in `$1 + INTERVAL` Postgres would infer $1 as an interval
    and fail every tick with « timestamp with time zone <= interval ».
    """
    return await get_pool().fetch(
        f"""
        UPDATE customs SET reminded_at = $1::timestamptz
        WHERE status IN {OPEN} AND mode = 'fixed' AND reminded_at IS NULL
          AND start_at IS NOT NULL
          AND start_at <= $1::timestamptz + INTERVAL '15 minutes' AND start_at > $1::timestamptz
        RETURNING *
        """,
        now,
    )


async def expire_due(now: dt.datetime) -> list[asyncpg.Record]:
    return await get_pool().fetch(
        f"""
        UPDATE customs SET status = 'cancelled'
        WHERE status IN {OPEN}
          AND COALESCE(start_at + INTERVAL '6 hours', created_at + INTERVAL '24 hours') <= $1::timestamptz
        RETURNING *
        """,
        now,
    )

"""The LoLdle collection: every champion a member has found since the grande MAJ launch.

It is derived from `loldle_results` by one idempotent upsert, run after each win and at startup:
wins made by the Activity's process, or while the bot was down, are caught up the same way.
A champion turns gold the first time it is found in 3 tries or fewer, and stays gold.

Splash arts are downloaded once from Data Dragon and kept under `data/splash` (a volume).
"""

from __future__ import annotations

import asyncio
import datetime as dt
from dataclasses import dataclass
from pathlib import Path

import aiohttp
from loguru import logger

from bot.cogs.loldle import catalog, hints
from bot.db.client import get_pool

SPLASH_DIR = Path("data/splash")
SPLASH_TIMEOUT = aiohttp.ClientTimeout(total=5)
PAGE_SIZE = 30

SYNC_SQL = """
INSERT INTO loldle_collection (guild_id, user_id, champion_id, first_day, gold)
SELECT r.guild_id, r.user_id, d.champion_id, MIN(r.day), BOOL_OR(r.tries <= 3)
FROM loldle_results r
JOIN loldle_days d ON d.guild_id = r.guild_id AND d.day = r.day
JOIN seasons s ON s.guild_id = r.guild_id AND s.number = 1
WHERE r.guild_id = $1 AND r.solved_at >= s.started_at
GROUP BY r.guild_id, r.user_id, d.champion_id
ON CONFLICT (guild_id, user_id, champion_id) DO UPDATE
SET gold = loldle_collection.gold OR EXCLUDED.gold,
    first_day = LEAST(loldle_collection.first_day, EXCLUDED.first_day)
WHERE loldle_collection.gold IS DISTINCT FROM (loldle_collection.gold OR EXCLUDED.gold)
   OR loldle_collection.first_day > EXCLUDED.first_day
"""


@dataclass(frozen=True)
class Entry:
    champion_id: str
    first_day: dt.date
    gold: bool


async def sync(guild_id: int) -> int:
    """Bring the collection up to date with the results. Returns the rows written."""
    status = await get_pool().execute(SYNC_SQL, guild_id)
    return int(status.rsplit(" ", 1)[-1])


async def collection(guild_id: int, user_id: int) -> list[Entry]:
    rows = await get_pool().fetch(
        "SELECT champion_id, first_day, gold FROM loldle_collection"
        " WHERE guild_id = $1 AND user_id = $2 ORDER BY first_day DESC, champion_id",
        guild_id,
        user_id,
    )
    return [Entry(r["champion_id"], r["first_day"], r["gold"]) for r in rows]


def collection_text(entries: list[Entry], *, total: int, page: int, names: dict[str, str]) -> tuple[str, int]:
    """The /profil Collection page: the count, then the champions, gold ones starred."""
    gold = sum(e.gold for e in entries)
    pages = max(1, -(-len(entries) // PAGE_SIZE))
    page = min(max(0, page), pages - 1)
    head = f"📚 **{len(entries)} / {total} champions · {gold} en or**"
    if not entries:
        return head + "\nTrouve le champion du jour au LoLdle pour commencer ta collection.", 1
    chunk = entries[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]
    body = " · ".join(("⭐ " if e.gold else "") + names.get(e.champion_id, e.champion_id) for e in chunk)
    footer = f"\n-# Page {page + 1}/{pages} · ⭐ trouvé en 3 essais ou moins" if pages > 1 else ""
    return f"{head}\n{body}{footer}", pages


async def splash(champion_id: str, session: aiohttp.ClientSession, *, root: Path = SPLASH_DIR) -> bytes | None:
    """The champion's splash art, from the disk cache or Data Dragon. None if it cannot be had."""
    champion = catalog.load().get(champion_id)
    if champion is None:  # only catalogue ids ever become a file name
        return None
    path = root / f"{champion.id}.jpg"
    if path.exists():
        return await asyncio.to_thread(path.read_bytes)
    try:
        async with session.get(champion.splash, timeout=SPLASH_TIMEOUT) as resp:
            if resp.status != 200:
                raise hints.HintUnavailable(f"HTTP {resp.status}")
            body = await resp.read()
        if len(body) > hints.MAX_BYTES:
            raise hints.HintUnavailable("image too large")
    except (aiohttp.ClientError, TimeoutError, hints.HintUnavailable) as exc:
        logger.warning(f"LoLdle: splash for {champion_id} unavailable: {exc}")
        return None

    def save() -> None:
        root.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_bytes(body)
        tmp.replace(path)  # never a half-written file in the cache

    try:
        await asyncio.to_thread(save)
    except OSError as exc:
        logger.warning(f"LoLdle: could not cache the splash of {champion_id}: {exc}")
    return body

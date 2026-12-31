"""Levels: pure rules, no Discord and no database.

Calibrated on the server's real activity (docs/grande-maj/README.md § Stats réelles): voice is huge
(median 14 h a week) and text is light (median 3 paying minutes a day), so voice is capped per day
or the level would only measure who leaves Discord open.
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import lru_cache
from typing import Any

MESSAGE_XP = 20
MESSAGE_COOLDOWN = 60  # seconds: one paying message per minute, as on MEE6
MIN_CHARS = 5  # "ok", "mdr", a lone emoji: not worth XP
FULL_VOICE_MINUTES = 120  # 1 XP a minute for the first two hours of the day...
MAX_VOICE_MINUTES = 360  # ...then one every two minutes until six hours, then nothing
ROLE_TIERS = tuple(range(10, 101, 10))
LEVEL_REWARD_PER_LEVEL = 20
FIRST_LEVEL_COST = 200
GROWTH = 1.1
MAX_LEVEL = 500  # only bounds the threshold table; nobody gets near it


def cost(level: int) -> int:
    """XP needed to go from level-1 to `level` (level >= 1)."""
    return int(FIRST_LEVEL_COST * GROWTH ** (level - 1))


@lru_cache(maxsize=1)
def _thresholds() -> tuple[int, ...]:
    """Total XP at which each level starts: index n is the XP needed to reach level n."""
    total, out = 0, [0]
    for n in range(1, MAX_LEVEL + 1):
        total += cost(n)
        out.append(total)
    return tuple(out)


def level_of(xp: int) -> int:
    thresholds = _thresholds()
    lo, hi = 0, len(thresholds) - 1
    while lo < hi:  # last level whose threshold is <= xp
        mid = (lo + hi + 1) // 2
        if thresholds[mid] <= xp:
            lo = mid
        else:
            hi = mid - 1
    return lo


def progress(xp: int) -> tuple[int, int, int]:
    """(level, XP earned inside it, cost of the next level)."""
    level = level_of(xp)
    return level, xp - _thresholds()[level], cost(level + 1)


def message_counts(content: str, has_attachments: bool) -> bool:
    return has_attachments or len(content.strip()) >= MIN_CHARS


def voice_xp(minute_index: int) -> int:
    """XP for the member's `minute_index`-th paying voice minute of the day (0 = first)."""
    if minute_index < FULL_VOICE_MINUTES:
        return 1
    if minute_index < MAX_VOICE_MINUTES and minute_index % 2 == 0:
        return 1
    return 0


def is_listener(member: Any) -> bool:
    """A real person who can hear the channel: not a bot, not deafened by themselves or a mod."""
    return not member.bot and not member.deaf and not member.self_deaf


def eligible_listeners(members: Iterable[Any]) -> int:
    return sum(1 for m in members if is_listener(m))


def role_tier(level: int) -> int | None:
    if level < ROLE_TIERS[0]:
        return None
    return min(level // 10 * 10, ROLE_TIERS[-1])


def season_rewards(old_level: int, new_level: int) -> list[tuple[int, int]]:
    """(level, coins) for every season level crossed, each paid once."""
    return [(n, n * LEVEL_REWARD_PER_LEVEL) for n in range(old_level + 1, new_level + 1)]

"""Wrapped rules that need no Discord and no database: dates, ranks, titles of the year."""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from typing import Literal
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")
YEAR = 2026
PERIOD_START = dt.datetime(2026, 1, 1, tzinfo=PARIS)
RELEASE_AT = dt.datetime(2026, 12, 4, 20, 0, tzinfo=PARIS)
AVAILABLE_UNTIL = dt.datetime(2027, 1, 31, 23, 59, 59, tzinfo=PARIS)
SESSION_CAP_HOURS = 12  # a session left open by a bot outage would otherwise count the outage
NIGHT_HOURS = range(0, 5)  # 0 h → 4 h 59, Paris time
TOP_HALF = 50


def availability(now: dt.datetime) -> Literal["before", "open", "closed"]:
    if now < RELEASE_AT:
        return "before"
    return "open" if now <= AVAILABLE_UNTIL else "closed"


def flattering_rank(rank: int | None, n: int) -> str | None:
    """Shown only when it flatters: nobody is told they are in the bottom half."""
    if rank is None or n <= 0:
        return None
    if rank == 1:
        return "1er du serveur"
    pct = math.ceil(rank / n * 100)
    return f"Top {pct} % du serveur" if pct <= TOP_HALF else None


def ranks(values: dict[int, float]) -> dict[int, int]:
    """Competition ranking (1, 1, 3): ties share a rank. A zero or less has no rank at all."""
    ordered = sorted((v for v in values.values() if v and v > 0), reverse=True)
    first = {}
    for i, v in enumerate(ordered, start=1):
        first.setdefault(v, i)
    return {uid: first[v] for uid, v in values.items() if v and v > 0}


def best_streak(days: list[dt.date]) -> int:
    best = run = 0
    previous = None
    for day in sorted(set(days)):
        run = run + 1 if previous and day - previous == dt.timedelta(days=1) else 1
        best = max(best, run)
        previous = day
    return best


@dataclass(frozen=True)
class Archetype:
    key: str
    emoji: str
    title: str
    phrase: str
    metric: str | None
    minimum: float = 0


ARCHETYPES: tuple[Archetype, ...] = (
    Archetype("voice", "🎙️", "Pilier du vocal", "Le vocal ne serait pas pareil sans toi.", "voice_seconds", 10 * 3600),
    Archetype("talker", "💬", "Moulin à paroles", "Tu as fait vivre le chat toute l'année.", "messages", 200),
    Archetype("night", "🦉", "Oiseau de nuit", "Le serveur s'endort, toi tu te réveilles.", "night_share", 0.2),
    Archetype("dj", "🎧", "DJ du serveur", "Les playlists du serveur, c'est toi.", "tracks", 20),
    Archetype("gambler", "🎲", "Parieur fou", "Jamais un match sans une petite mise.", "bets", 10),
    Archetype("golden", "💰", "Main en or", "Tes paris ont rapporté gros.", "net_bets", 1),
    Archetype("seer", "🔮", "Devin", "Les champions du LoLdle n'ont pas de secret pour toi.", "loldle_wins", 5),
    Archetype("organiser", "🛠️", "Organisateur", "Grâce à toi, les customs ont eu lieu.", "customs_organised", 1),
)
QUIET = Archetype("quiet", "👻", "Discret mais présent", "Toujours là, sans faire de bruit.", None)
BY_KEY = {a.key: a for a in (*ARCHETYPES, QUIET)}
RANKED_METRICS = tuple(a.metric for a in ARCHETYPES if a.metric)
NIGHT_MIN_MESSAGES = 50


def _eligible(archetype: Archetype, stats: dict) -> bool:
    value = stats.get(archetype.metric or "") or 0
    if value < archetype.minimum:
        return False
    return archetype.key != "night" or (stats.get("messages") or 0) >= NIGHT_MIN_MESSAGES


def pick_archetype(stats: dict, member_ranks: dict[str, int], n: int) -> Archetype:
    """The dimension where the member stands highest (rank / n), ties in list order."""
    best: tuple[float, Archetype] | None = None
    for archetype in ARCHETYPES:
        rank = member_ranks.get(archetype.metric or "")
        if rank is None or not _eligible(archetype, stats):
            continue
        score = rank / max(n, 1)
        if best is None or score < best[0]:
            best = (score, archetype)
    return best[1] if best else QUIET


def _rankable(stats: dict, metric: str) -> float:
    """A night share over a handful of messages is noise: it must not push real owls down."""
    if metric == "night_share" and (stats.get("messages") or 0) < NIGHT_MIN_MESSAGES:
        return 0
    return stats.get(metric) or 0


def finalize(raw: dict[int, dict]) -> dict[int, dict]:
    n = len(raw)
    per_metric = {m: ranks({uid: _rankable(s, m) for uid, s in raw.items()}) for m in RANKED_METRICS}
    out = {}
    for uid, stats in raw.items():
        member_ranks = {m: r[uid] for m, r in per_metric.items() if uid in r}
        out[uid] = {**stats, "n": n, "ranks": member_ranks, "archetype": pick_archetype(stats, member_ranks, n).key}
    return out


ACTIVITY_KEYS = ("messages", "voice_seconds", "tracks", "bets", "loldle_wins", "customs_played", "claims")


def has_data(stats: dict) -> bool:
    return any((stats.get(k) or 0) > 0 for k in ACTIVITY_KEYS)

"""The customs rules that need no Discord and no database, so they can be tested by value."""

from __future__ import annotations

import datetime as dt
import json
import random
import re
from collections import Counter
from zoneinfo import ZoneInfo

from bot.cogs.customs.lolamis import Slot, Teams

PARIS = ZoneInfo("Europe/Paris")
PLAYERS = 10
MIN_SLOTS, MAX_SLOTS = 2, 5
REMIND_BEFORE = dt.timedelta(minutes=15)
EXPIRE_AFTER_START = dt.timedelta(hours=6)
EXPIRE_AFTER_CREATION = dt.timedelta(hours=24)

_TIME = re.compile(r"^(\d{1,2})(?:[h:](\d{2})?)?$", re.IGNORECASE)


def parse_time(text: str, now: dt.datetime) -> dt.datetime:
    """`21h`, `21h30`, `21:30` or `21` → that time in Paris: today, or tomorrow if already past."""
    m = _TIME.match(text.strip())
    if not m:
        raise ValueError(f"heure invalide : {text!r}")
    hour, minute = int(m.group(1)), int(m.group(2) or 0)
    if hour > 23 or minute > 59:
        raise ValueError(f"heure invalide : {text!r}")
    local_now = now.astimezone(PARIS)
    t = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if t <= local_now:
        t += dt.timedelta(days=1)
    return t


def parse_slots(text: str, now: dt.datetime) -> list[dt.datetime]:
    slots = sorted({parse_time(part, now) for part in re.split(r"[\s,;]+", text.strip()) if part})
    if not MIN_SLOTS <= len(slots) <= MAX_SLOTS:
        raise ValueError(f"il faut entre {MIN_SLOTS} et {MAX_SLOTS} créneaux")
    return slots


def split_roster(signups: list) -> tuple[list, list]:
    """Signups arrive in signup order; the first ten play, the rest wait in that same order."""
    return list(signups[:PLAYERS]), list(signups[PLAYERS:])


def vote_winner(counts: dict[dt.datetime, int]) -> dt.datetime | None:
    full = [slot for slot, n in counts.items() if n >= PLAYERS]
    return min(full) if full else None


def expires_at(start_at: dt.datetime | None, created_at: dt.datetime) -> dt.datetime:
    return start_at + EXPIRE_AFTER_START if start_at else created_at + EXPIRE_AFTER_CREATION


def swap(teams: Teams, a: int, b: int) -> Teams:
    """Swap two players' places: lane within a team, side *and* lane across teams."""
    slots = {s.person_id: ("blue", s.lane) for s in teams.blue} | {s.person_id: ("red", s.lane) for s in teams.red}
    if a not in slots or b not in slots or a == b:
        raise ValueError("joueurs invalides")
    slots[a], slots[b] = slots[b], slots[a]

    def side(name: str) -> tuple[Slot, ...]:
        return tuple(sorted((Slot(p, lane) for p, (s, lane) in slots.items() if s == name), key=lambda x: x.lane))

    return Teams(side("blue"), side("red"), teams.p_blue)


def _place(player: int, slots: tuple[Slot, ...], into: int) -> tuple[Slot, ...]:
    return tuple(Slot(into, s.lane) if s.person_id == player else s for s in slots)


def replace(teams: Teams, out: int, into: int) -> Teams:
    """`into` takes the side and the lane of `out`."""
    ids = teams.person_ids()
    if out not in ids or into in ids:
        raise ValueError("joueurs invalides")
    return Teams(_place(out, teams.blue, into), _place(out, teams.red, into), teams.p_blue)


def same_sides(a: Teams, b: Teams) -> bool:
    return {s.person_id for s in a.blue} == {s.person_id for s in b.blue}


# --- formats --------------------------------------------------------------

BALANCED, CAPTAINS, RANDOM, REMATCH = "balanced", "captains", "random", "rematch"
FORMATS = {  # key → emoji, name, what the member reads before choosing
    BALANCED: ("⚖️", "Équilibré", "le générateur fait deux équipes proches"),
    CAPTAINS: ("👑", "Capitaines", "deux capitaines choisissent chacun leur tour"),
    RANDOM: ("🎲", "Hasard", "équipes et postes tirés au sort"),
    REMATCH: ("🔄", "Revanche", "mêmes équipes, côtés inversés"),
}
LANE_COUNT = 5


def random_teams(ids: list[int], rng: random.Random) -> Teams:
    order = rng.sample(ids, len(ids))
    return Teams(
        tuple(Slot(p, lane) for lane, p in enumerate(order[:LANE_COUNT])),
        tuple(Slot(p, lane) for lane, p in enumerate(order[LANE_COUNT:])),
        0.5,
    )


def rematch(teams: Teams) -> Teams:
    return Teams(teams.red, teams.blue, 1 - teams.p_blue)


# --- score ----------------------------------------------------------------


def teams_of(game) -> Teams:
    data = game["teams"]
    return Teams.from_json(json.loads(data) if isinstance(data, str) else data)


def series_score(games: list) -> tuple[int, int] | None:
    """(blue, red) wins of the two teams on the last game's card, or None when it is their first game.

    A rematch always swaps the sides, so the team now in blue was in red one game earlier."""
    if not games:
        return None
    last = games[-1]
    series = [g for g in games if g["series"] == last["series"]]
    if len(series) < 2:
        return None
    blue = red = 0
    for g in series:
        if g["winner"] is None:
            continue
        swapped = (last["number"] - g["number"]) % 2 == 1
        if (g["winner"] == "blue") != swapped:
            blue += 1
        else:
            red += 1
    return blue, red


def most_wins(games: list) -> list[tuple[int, int]]:
    """The player(s) with the most wins of the evening, and that number."""
    wins = Counter(s.person_id for g in games if g["winner"] is not None for s in getattr(teams_of(g), g["winner"]))
    best = max(wins.values(), default=0)
    return sorted((pid, n) for pid, n in wins.items() if n == best)


# --- captains' draft ------------------------------------------------------
#
# A plain dict, stored as JSON on the custom: {"game": number being redone or None, "captains": [blue, red],
# "pool": [players left], "blue": [[player, lane], …], "red": […]}. A captain takes the lane left free.

DRAFT_ORDER = ("blue", "red", "red", "blue", "blue", "red", "red", "blue")


def new_draft(blue: int, red: int, ids: list[int], game: int | None) -> dict:
    if blue == red or blue not in ids or red not in ids or len(ids) != PLAYERS:
        raise ValueError("capitaines invalides")
    pool = [p for p in ids if p not in (blue, red)]
    return {"game": game, "captains": [blue, red], "pool": pool, "blue": [], "red": []}


def draft_turn(draft: dict) -> str | None:
    """Whose turn it is, or None when the teams are complete."""
    done = len(draft["blue"]) + len(draft["red"])
    return DRAFT_ORDER[done] if done < len(DRAFT_ORDER) else None


def _free_lanes(draft: dict, side: str) -> list[int]:
    taken = {lane for _, lane in draft[side]}
    return [lane for lane in range(LANE_COUNT) if lane not in taken]


def draft_lanes(draft: dict) -> list[int]:
    side = draft_turn(draft)
    return _free_lanes(draft, side) if side else []


def draft_pick(draft: dict, player: int, lane: int) -> dict:
    side = draft_turn(draft)
    if side is None or player not in draft["pool"] or lane not in _free_lanes(draft, side):
        raise ValueError("choix invalide")
    return draft | {"pool": [p for p in draft["pool"] if p != player], side: [*draft[side], [player, lane]]}


def draft_teams(draft: dict) -> Teams:
    def side(name: str, captain: int) -> tuple[Slot, ...]:
        rows = [*draft[name], [captain, _free_lanes(draft, name)[0]]]
        return tuple(Slot(p, lane) for p, lane in sorted(rows, key=lambda r: r[1]))

    blue, red = draft["captains"]
    return Teams(side("blue", blue), side("red", red), 0.5)

"""What /custom classement and /custom stats show, read from lol-amis' answers. Pure: no Discord call, no database.

Games recorded from Discord have no KDA nor note until they are imported from the League client: wins are
counted over every game, the rest over the imported ones.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

import discord

from bot.cogs.customs.embeds import LANES
from bot.cogs.customs.lolamis import Person

MIN_GAMES = 3  # below, a player is ranked after the others, as on the lol-amis site
TOP = 10
SORTS = {"note": "Note", "win": "Victoires", "kda": "KDA", "mvp": "MVP"}


@dataclass(frozen=True)
class Row:
    person_id: int
    name: str
    games: int
    wins: int
    note: float | None
    kda: float | None
    mvp: int

    @property
    def rate(self) -> float:
        return self.wins / self.games


def ranking(stats: dict, games: list[dict], persons: Mapping[int, Person]) -> list[Row]:
    """One row per (not archived) player who has played, in no particular order."""
    played: dict[int, list[int]] = {}
    for game in games:
        for side in ("blue", "red"):
            for slot in game[side]:
                count = played.setdefault(int(slot["person_id"]), [0, 0])
                count[0] += 1
                count[1] += game["winner"] == side
    known = {int(p["person_id"]): p for p in stats.get("players") or ()}
    rows = []
    for pid, (total, wins) in played.items():
        if pid in persons:
            p = known.get(pid, {})
            rows.append(Row(pid, persons[pid].name, total, wins, p.get("note"), p.get("kda"), int(p.get("mvp") or 0)))
    return rows


_VALUES: dict[str, Callable[[Row], float | None]] = {
    "note": lambda r: r.note,
    "win": lambda r: r.rate,
    "kda": lambda r: r.kda,
    "mvp": lambda r: r.mvp,
}


def usable_sort(rows: list[Row], sort: str) -> str:
    """`sort`, or wins when nobody has that number yet."""
    return sort if any(_VALUES[sort](r) for r in rows) else "win"


def ordered(rows: list[Row], sort: str) -> list[Row]:
    def key(r: Row) -> tuple:
        value = _VALUES[sort](r)
        return r.games < MIN_GAMES, value is None, -(value or 0), -r.rate, -r.games, r.name.lower()

    return sorted(rows, key=key)


def shown(rows: list[Row], asker: int | None) -> list[tuple[int, Row]]:
    """(rank, row) of the top, plus the asker's own row when it is further down."""
    ranked = list(enumerate(rows, start=1))
    return ranked[:TOP] + [(n, r) for n, r in ranked[TOP:] if r.person_id == asker]


def number(value: float | None, digits: int = 1) -> str:
    return "—" if value is None else f"{value:.{digits}f}".replace(".", ",")


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' if n > 1 else ''}"


def _name(text: str) -> str:
    return discord.utils.escape_markdown(text)


def highlights(stats: dict) -> list[tuple[str, str]]:
    """(title, text) of the fields under the ranking; a field with nothing to say is left out."""
    streaks = stats.get("streaks") or {}
    runs = [f"🔥 {_name(s['name'])} : {plural(s['streak'], 'victoire')}" for s in (streaks.get("hot") or ())[:3]]
    runs += [f"🧊 {_name(s['name'])} : {plural(-s['streak'], 'défaite')}" for s in (streaks.get("cold") or ())[:3]]

    def duos(key: str) -> list[str]:
        return [
            f"{_name(d['a'])} + {_name(d['b'])} : {d['wins']} V – {d['games'] - d['wins']} D"
            for d in (stats.get(key) or ())[:3]
        ]

    records = []
    for r in stats.get("records") or ():
        value = r["value"]
        if isinstance(value, float):
            text = number(value, 2 if r["key"] == "kda" else 1)
        else:
            text = f"{value:,}".replace(",", " ")
        champion = f" ({r['champion']})" if r.get("champion") else ""
        records.append(f"{r['label']} : **{text}** · {_name(r['name'])}{champion}")
    fields = [
        ("Séries en cours", runs),
        ("🤝 Meilleurs duos", duos("best_duos")),
        ("💀 Duos maudits", duos("worst_duos")),
        ("🏅 Records", records),
    ]
    return [(title, "\n".join(lines)[:1024]) for title, lines in fields if lines]


def ranking_text(rows: list[tuple[int, Row]]) -> str:
    """The ranking without its picture."""
    return "\n".join(
        f"{n}. **{_name(r.name)}** · {r.wins} V – {r.games - r.wins} D · {r.rate:.0%} · KDA {number(r.kda, 2)} · "
        f"note {number(r.note)}"
        for n, r in rows
    )


@dataclass(frozen=True)
class Lane:
    lane: int
    label: str
    games: int
    wins: int


@dataclass(frozen=True)
class PlayerStats:
    games: int
    wins: int
    note: float | None
    kda: float | None
    mvp: int
    ace: int
    lanes: tuple[Lane, ...]  # only those played, the most played first
    champions: tuple[tuple[str, int, int], ...]  # name, games, wins
    streak: int  # negative: defeats
    mate: tuple[str, int, int] | None
    recent: tuple[tuple[bool, float | None], ...]  # won, note; the latest first


def player(data: dict) -> PlayerStats:
    lanes = [Lane(int(x["lane"]), str(x["label"]), int(x["games"]), int(x["wins"])) for x in data.get("lanes") or ()]
    lanes = sorted((x for x in lanes if x.games), key=lambda x: -x.games)
    ingame, mate = data.get("ingame") or {}, data.get("best_mate")
    return PlayerStats(
        games=sum(x.games for x in lanes),
        wins=sum(x.wins for x in lanes),
        note=ingame.get("note"),
        kda=ingame.get("kda"),
        mvp=int(ingame.get("mvp") or 0),
        ace=int(ingame.get("ace") or 0),
        lanes=tuple(lanes),
        champions=tuple((c["name"], c["games"], c["wins"]) for c in (data.get("champions") or ())[:5]),
        streak=int(data.get("streak") or 0),
        mate=(mate["name"], mate["games"], mate["wins"]) if mate else None,
        recent=tuple((bool(g["won"]), g.get("note")) for g in (data.get("recent") or ())[:10]),
    )


def player_footer(p: PlayerStats) -> str:
    """The running streak and the best teammate, in a line."""
    parts = []
    if abs(p.streak) > 1:
        parts.append(f"{'🔥' if p.streak > 0 else '🧊'} {abs(p.streak)} {'victoires' if p.streak > 0 else 'défaites'}"
                     " d'affilée")  # fmt: skip
    if p.mate:
        name, games, wins = p.mate
        parts.append(f"🤝 Meilleur duo : {_name(name)} ({wins} V – {games - wins} D)")
    return " · ".join(parts)


def player_text(p: PlayerStats) -> str:
    """The card without its picture."""
    lines = [
        f"**{p.wins} V – {p.games - p.wins} D** ({p.wins / p.games:.0%}) · note {number(p.note)} · "
        f"KDA {number(p.kda, 2)} · {p.mvp} MVP"
    ]
    lines += [f"{LANES[x.lane]} : {x.label} · {x.wins} V – {x.games - x.wins} D" for x in p.lanes]
    return "\n".join(lines)

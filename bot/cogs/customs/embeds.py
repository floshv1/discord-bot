"""Customs cards: the signup card (fixed time or slot vote) and the teams card of the evening."""

from __future__ import annotations

import datetime as dt

import discord

from bot.cogs.customs.lolamis import Teams
from bot.cogs.customs.rules import BALANCED, FORMATS, PARIS, PLAYERS, draft_turn

LANES = ("Top", "Jgl", "Mid", "ADC", "Sup")
BLUE, RED = discord.Color.blue(), discord.Color.red()


def hhmm(t: dt.datetime) -> str:
    return t.astimezone(PARIS).strftime("%Hh%M").replace("h00", "h")


def _bar(n: int) -> str:
    filled = min(n, PLAYERS)
    return "▓" * filled + "░" * (PLAYERS - filled)


MAX_NAMES = 15  # per line: an embed field holds 1 024 characters


def _names(names: list[str]) -> str:
    more = f" +{len(names) - MAX_NAMES}" if len(names) > MAX_NAMES else ""
    return " · ".join(names[:MAX_NAMES]) + more if names else "—"


def _with_action(e: discord.Embed, custom) -> discord.Embed:
    """The last thing done, in small: anyone signed up can act, so the card says who did."""
    action = custom.get("last_action")
    if action:
        e.description = (f"{e.description}\n" if e.description else "") + f"-# {action}"
    return e


def build_signup_embed(
    custom,
    *,
    players: list[str],
    waiting: list[str],
    votes: list[tuple[dt.datetime, list[str]]] | None,
    unavailable: list[str] | None = None,
) -> discord.Embed:
    if custom["mode"] == "vote":
        title = "⚔️ Custom 5v5 — quand êtes-vous dispo ?"
        desc = "Coche **tous** les créneaux où tu peux jouer. Le premier à 10 l'emporte."
    else:
        title = f"⚔️ Custom 5v5 — {hhmm(custom['start_at'])}"
        desc = "Clique **✋ Je joue** pour t'inscrire. Au-delà de 10, tu passes en liste d'attente."
    e = discord.Embed(title=title, description=f"Organisée par <@{custom['organiser_id']}>\n{desc}", color=BLUE)
    if votes is not None:
        for slot, names in votes:
            e.add_field(name=f"{hhmm(slot)}  {_bar(len(names))}  {len(names)}", value=_names(names), inline=False)
        if unavailable:
            e.add_field(name=f"🚫 Pas dispo ({len(unavailable)})", value=_names(unavailable), inline=False)
    else:
        e.add_field(name=f"Inscrits ({len(players)}/{PLAYERS})", value=" · ".join(players) or "—", inline=False)
        if waiting:
            e.add_field(name=f"Liste d'attente ({len(waiting)})", value=_names(waiting), inline=False)
    return _with_action(e, custom)


def build_teams_embed(
    custom,
    *,
    number: int,
    teams: Teams,
    names: dict[int, str],
    ranks: dict[int, str],
    winner: str | None,
    score: tuple[int, int] | None,
    fmt: str = BALANCED,
    unrecorded: bool = False,
    picture: str | None = None,
) -> discord.Embed:
    """The teams as text, or around the attached file named `picture`, which then shows the players."""
    blue_pct = round(teams.p_blue * 100)
    title = f"⚔️ Custom — partie {number}"
    if fmt in FORMATS and fmt != BALANCED:
        title += f" · {FORMATS[fmt][0]} {FORMATS[fmt][1]}"
    series = f" · Série : 🔵 {score[0]} – {score[1]} 🔴" if score else ""
    e = discord.Embed(
        title=title,
        description=f"Équilibre **{blue_pct} / {100 - blue_pct}**{series}",
        color=BLUE if winner == "blue" else RED if winner == "red" else discord.Color.blurple(),
    )

    def side(slots) -> str:
        rows = sorted(slots, key=lambda s: s.lane)
        return "\n".join(
            f"`{LANES[s.lane]}` {names.get(s.person_id, '?')}"
            + (f" *({ranks[s.person_id]})*" if ranks.get(s.person_id) else "")
            for s in rows
        )

    if picture:
        e.description = None  # the picture already has the odds and the score
        e.set_image(url=f"attachment://{picture}")
    else:
        e.add_field(name="🔵 Bleu" + (" 🏆" if winner == "blue" else ""), value=side(teams.blue), inline=True)
        e.add_field(name="🔴 Rouge" + (" 🏆" if winner == "red" else ""), value=side(teams.red), inline=True)
    if unrecorded:
        e.set_footer(text="⚠️ Résultat non enregistré dans lol-amis — /custom corriger pour réessayer.")
    return _with_action(e, custom)


def build_draft_embed(custom, draft: dict, *, names: dict[int, str], ranks: dict[int, str]) -> discord.Embed:
    """The two teams filling up, whose turn it is and who is left."""

    def label(pid: int) -> str:
        return names.get(pid, "?") + (f" *({ranks[pid]})*" if ranks.get(pid) else "")

    turn = draft_turn(draft)
    captain = dict(zip(("blue", "red"), draft["captains"], strict=True))
    e = discord.Embed(
        title="👑 Les capitaines font les équipes",
        description=f"Au tour de {names.get(captain[turn], '?')} : clique **👑 Choisir**.\n"
        "Chaque capitaine jouera le poste qu'il laisse libre.",
        color=BLUE if turn == "blue" else RED,
    )
    for side, title in (("blue", "🔵 Bleu"), ("red", "🔴 Rouge")):
        rows = [f"👑 {label(captain[side])}"]
        rows += [f"`{LANES[lane]}` {label(pid)}" for pid, lane in sorted(draft[side], key=lambda r: r[1])]
        e.add_field(name=title, value="\n".join(rows), inline=True)
    e.add_field(name="Encore libres", value="\n".join(label(pid) for pid in draft["pool"]) or "—", inline=False)
    return _with_action(e, custom)


def build_closed_embed(custom, *, games: int, best: list[tuple[str, int]], reason: str) -> discord.Embed:
    """`best`: the player(s) with the most wins; not worth a line when half the evening shares it."""
    e = discord.Embed(title="⚔️ Custom terminée", description=reason, color=discord.Color.dark_grey())
    if games:
        text = f"{games} partie{'s' if games > 1 else ''}"
        if games > 1 and 0 < len(best) <= 5:
            wins = best[0][1]
            names = ", ".join(name for name, _ in best)
            text += f"\n🏆 Le plus de victoires : {names} ({wins} victoire{'s' if wins > 1 else ''})"
        text += "\n-# 📊 `/custom classement` et `/custom stats`"
        e.add_field(name="Soirée", value=text, inline=False)
    return e

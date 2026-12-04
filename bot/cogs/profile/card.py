"""The /profil card (1080×1350). Levels and ranks only, never raw counters: the yearly Wrapped
is where hours and message counts are revealed, the profile must not spoil it."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from PIL import ImageDraw

from bot import render
from bot.cogs.customs.embeds import LANES

WIDTH, HEIGHT = 1080, 1350
MUTED = (200, 196, 214)
GOLD = (232, 185, 49)
ACCENT = (150, 110, 255)


@dataclass(frozen=True)
class ProfileData:
    name: str
    color: render.RGB
    global_level: int
    role_name: str | None
    season_number: int
    season_level: int
    season_rank: int | None
    season_xp_in_level: int
    season_xp_needed: int
    lol_rank: str | None
    lol_lane: str | None


def favourite_lane(teams_rows: Iterable[Any], person_id: int) -> str | None:
    """The lane this person played most in customs, or None if they never played."""
    counts: Counter[int] = Counter()
    for row in teams_rows:
        teams = row["teams"]
        if isinstance(teams, str):
            teams = json.loads(teams)
        for side in ("blue", "red"):
            for slot in teams.get(side) or []:
                if slot.get("person_id") == person_id and 0 <= int(slot.get("lane", -1)) < len(LANES):
                    counts[int(slot["lane"])] += 1
    if not counts:
        return None
    lane, _ = max(counts.items(), key=lambda kv: (kv[1], -kv[0]))
    return LANES[lane]


def render_profile(data: ProfileData, avatar: bytes | None) -> bytes:
    img = render.gradient((24, 22, 40), (12, 12, 18), (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(img)
    disc = render.avatar_disc(avatar, 280, data.name)
    img.alpha_composite(disc, (WIDTH // 2 - disc.width // 2, 110))
    name = render.clean_text(data.name)[:24] or "?"
    draw.text((WIDTH // 2, 450), name, font=render.font(64, True), fill=data.color, anchor="mm")

    chips = [f"Niveau global {data.global_level}"] + ([data.role_name] if data.role_name else [])
    widths = [int(draw.textlength(render.clean_text(c), font=render.font(28, True))) + 48 for c in chips]
    x = WIDTH // 2 - (sum(widths) + 16 * (len(widths) - 1)) // 2
    for text in chips:
        x = render.chip(img, x, 510, text, render.TEXT, (255, 255, 255, 28))

    # Season panel
    render.rounded(img, (80, 640, WIDTH - 80, 980), (255, 255, 255, 18), 32)
    draw.text((130, 690), f"SAISON {data.season_number}", font=render.font(30, True), fill=MUTED)
    draw.text((130, 730), f"Niveau {data.season_level}", font=render.font(96, True), fill=render.TEXT)
    rank = f"#{data.season_rank}" if data.season_rank else "—"
    draw.text((WIDTH - 130, 700), "RANG", font=render.font(30, True), fill=MUTED, anchor="ra")
    draw.text((WIDTH - 130, 740), rank, font=render.font(84, True), fill=GOLD, anchor="ra")
    fraction = data.season_xp_in_level / data.season_xp_needed if data.season_xp_needed else 0
    render.progress_bar(img, 130, 880, WIDTH - 260, 28, fraction, ACCENT)
    draw.text(
        (130, 925),
        f"{data.season_xp_in_level} / {data.season_xp_needed} XP vers le niveau {data.season_level + 1}",
        font=render.font(28),
        fill=MUTED,
    )

    if data.lol_rank or data.lol_lane:
        render.rounded(img, (80, 1020, WIDTH - 80, 1180), (255, 255, 255, 18), 32)
        draw.text((130, 1050), "LEAGUE OF LEGENDS", font=render.font(30, True), fill=MUTED)
        parts = [p for p in (data.lol_rank, f"Poste préféré : {data.lol_lane}" if data.lol_lane else None) if p]
        draw.text(
            (130, 1100), "  ·  ".join(render.clean_text(p) for p in parts), font=render.font(40, True), fill=render.TEXT
        )

    draw.text((WIDTH // 2, HEIGHT - 70), "/profil", font=render.font(26), fill=(120, 116, 140), anchor="mm")
    return render.to_png(img)

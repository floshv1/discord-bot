"""The /profil card (1080×1350). Levels and ranks only, never raw counters: the yearly Wrapped
is where hours and message counts are revealed, the profile must not spoil it."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageDraw

from bot import render
from bot.cogs.customs.embeds import LANES
from bot.cogs.shop.style import DEFAULT_RESOLVED, Resolved
from bot.render import editions

WIDTH, HEIGHT = 1080, 1350
SCENE_SHADE = 0.35  # share of black over an edition scene: the card's text stays readable
MUTED = (200, 196, 214)
GOLD = (232, 185, 49)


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


def name_color_for(data: ProfileData, style: Resolved) -> render.RGB:
    """The role colour, unless the fitting room is trying a colour the member does not wear yet."""
    return style.name_color or data.color


def render_profile(
    data: ProfileData,
    avatar: bytes | None,
    style: Resolved = DEFAULT_RESOLVED,
    splash: bytes | None = None,
    badges: Sequence[str] = (),
) -> bytes:
    scene = editions.scene(style.scene, (WIDTH, HEIGHT)) if style.scene else None
    if scene is not None:  # a limited-edition scene, darkened so the text stays readable
        img = Image.blend(scene, Image.new("RGB", scene.size, (0, 0, 0)), SCENE_SHADE).convert("RGBA")
    elif style.splash_champion:
        img = render.splash_background(splash, style.bottom, (WIDTH, HEIGHT))
    else:
        img = render.gradient(style.top, style.bottom, (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(img)
    effect = style.frame.effect if style.frame is not None else None
    # An edition effect reaches past the ring: a smaller avatar keeps it clear of the name.
    disc = render.avatar_disc(avatar, 230 if effect else 280, data.name)
    if style.frame is not None:
        disc = render.styled_frame(disc, style.frame.colors, style.frame.glow, style.frame.effect)
    # Centred on the same point whatever the frame adds around it.
    img.alpha_composite(disc, (WIDTH // 2 - disc.width // 2, 250 - disc.height // 2))
    name = render.clean_text(data.name)[:24] or "?"
    draw.text((WIDTH // 2, 450), name, font=render.font(64, True), fill=name_color_for(data, style), anchor="mm")

    chips_y = 510
    if style.title:
        render.title_ribbon(img, WIDTH // 2, 495, style.title, style.accent)
        chips_y = 572
    chips = [f"Niveau global {data.global_level}"] + ([data.role_name] if data.role_name else [])
    widths = [int(draw.textlength(render.clean_text(c), font=render.font(28, True))) + 48 for c in chips]
    x = WIDTH // 2 - (sum(widths) + 16 * (len(widths) - 1)) // 2
    for text in chips:
        x = render.chip(img, x, chips_y, text, render.TEXT, (255, 255, 255, 28))

    # Season panel
    render.rounded(img, (80, 640, WIDTH - 80, 980), (255, 255, 255, 18), 32)
    draw.text((130, 690), f"SAISON {data.season_number}", font=render.font(30, True), fill=MUTED)
    draw.text((130, 730), f"Niveau {data.season_level}", font=render.font(96, True), fill=render.TEXT)
    rank = f"#{data.season_rank}" if data.season_rank else "—"
    draw.text((WIDTH - 130, 700), "RANG", font=render.font(30, True), fill=MUTED, anchor="ra")
    draw.text((WIDTH - 130, 740), rank, font=render.font(84, True), fill=GOLD, anchor="ra")
    fraction = data.season_xp_in_level / data.season_xp_needed if data.season_xp_needed else 0
    render.progress_bar(img, 130, 880, WIDTH - 260, 28, fraction, style.accent)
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

    if badges:
        render.badge_row(img, WIDTH // 2, 1205, list(badges)[:5], style.accent, max_width=WIDTH - 160)
    draw.text((WIDTH // 2, HEIGHT - 70), "/profil", font=render.font(26), fill=(120, 116, 140), anchor="mm")
    return render.to_png(img)

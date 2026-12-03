"""Wrapped cards: one 1080×1350 PNG per card, drawn from a member's frozen stats.

Pure Pillow, no Discord and no database, like `loldle/images.py`. The fonts have no emoji, so every
piece of user text goes through `clean_text` first (a box instead of « 🔥 » looks broken).
"""

from __future__ import annotations

import io
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from bot.cogs.loldle.images import _avatar_image
from bot.cogs.wrapped import rules

WIDTH, HEIGHT = 1080, 1350
MARGIN = 72
TEXT = (247, 245, 240)
MUTED = (247, 245, 240, 170)
ALL_CARDS = ("intro", "messages", "voice", "music", "coins", "games", "title", "recap")
MIN_TRACKS = 5
FOOTER_ROOM = 120

# Two-colour vertical gradients, one per card, so swiping feels like moving on.
PALETTES = {
    "intro": ((32, 18, 77), (196, 54, 116)),
    "messages": ((10, 61, 98), (20, 160, 152)),
    "voice": ((61, 16, 82), (230, 98, 64)),
    "music": ((14, 52, 36), (29, 185, 84)),
    "coins": ((66, 44, 8), (214, 160, 46)),
    "games": ((16, 30, 70), (80, 120, 220)),
    "title": ((20, 20, 24), (120, 40, 160)),
    "recap": ((24, 24, 30), (196, 54, 116)),
    "server": ((18, 22, 40), (64, 90, 200)),
}

REGULAR = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "DejaVuSans.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
)
BOLD = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    *REGULAR,
)


@lru_cache(maxsize=64)
def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in BOLD if bold else REGULAR:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def clean_text(text: str) -> str:
    """Drop emoji and invisible joiners: the bundled fonts would draw a box for each."""
    kept = [
        ch
        for ch in text
        if ord(ch) <= 0xFFFF and unicodedata.category(ch) not in ("So", "Cs", "Co", "Cn", "Mn", "Cf") or ch in "★☆♥"
    ]
    return " ".join("".join(kept).split())


def fmt(n: float) -> str:
    return f"{int(n):,}".replace(",", " ")


def hours(seconds: float) -> str:
    return fmt(seconds // 3600)


def duration(seconds: float) -> str:
    h, m = int(seconds // 3600), int(seconds % 3600 // 60)
    return f"{h} h {m:02d}" if h else f"{m} min"


@dataclass(frozen=True)
class CardContext:
    name: str
    avatar: bytes | None
    guild_name: str
    names: dict[int, str] = field(default_factory=dict)
    channels: dict[int, str] = field(default_factory=dict)


@dataclass
class Layout:
    kicker: str
    big: str = ""
    unit: str = ""
    lines: list[tuple[str, str]] = field(default_factory=list)
    badge: str | None = None
    avatar: bool = False
    since: str | None = None
    grid: bool = False  # two columns of figures (recap): six fit where three would in a list


def plan_cards(stats: dict) -> list[str]:
    def has(key: str, minimum: float = 1) -> bool:
        return (stats.get(key) or 0) >= minimum

    shown = {
        "intro": True,
        "messages": has("messages"),
        "voice": has("voice_seconds"),
        "music": has("tracks", MIN_TRACKS),
        "coins": has("bets") or has("claims"),
        "games": has("loldle_wins") or has("customs_played") or has("customs_organised"),
        "title": True,
        "recap": True,
    }
    return [key for key in ALL_CARDS if shown[key]]


def _rank(stats: dict, metric: str) -> str | None:
    return rules.flattering_rank(stats.get("ranks", {}).get(metric), stats.get("n", 0))


def _intro(stats: dict, ctx: CardContext) -> Layout:
    return Layout(
        kicker="Ton 2026",
        big=clean_text(ctx.name) or "Toi",
        unit=f"sur {clean_text(ctx.guild_name) or 'le serveur'}",
        lines=[("", "Une année de messages, de vocal,"), ("", "de musique et de paris."), ("", "On fait le bilan ?")],
        avatar=True,
    )


def _messages(stats: dict, ctx: CardContext) -> Layout:
    lines = []
    channel = ctx.channels.get(stats.get("top_channel_id") or 0)
    if channel:
        lines.append(("Ton salon préféré", "#" + clean_text(channel)))
    if stats.get("peak_hour") is not None:
        lines.append(("Ton heure de pointe", f"{stats['peak_hour']} h"))
    if (stats.get("night_share") or 0) >= 0.1:
        lines.append(("Entre minuit et 5 h", f"{round(stats['night_share'] * 100)} % de tes messages"))
    return Layout(
        "Tu as envoyé", fmt(stats.get("messages", 0)), "messages", lines, _rank(stats, "messages"), since="depuis mai"
    )


def _voice(stats: dict, ctx: CardContext) -> Layout:
    lines = [("Ta plus longue session", duration(stats.get("longest_session_seconds", 0)))]
    buddy = ctx.names.get(stats.get("buddy_id") or 0)
    if buddy and (stats.get("buddy_seconds") or 0) >= 3600:
        lines.append(("Ton binôme", f"{clean_text(buddy) or 'un ami'} · {hours(stats['buddy_seconds'])} h ensemble"))
    return Layout(
        "Tu as passé",
        hours(stats.get("voice_seconds", 0)),
        "heures en vocal",
        lines,
        _rank(stats, "voice_seconds"),
        since="depuis mai",
    )


def _music(stats: dict, ctx: CardContext) -> Layout:
    lines = [(f"#{i}", clean_text(f"{t[0]} · {t[2]}×")) for i, t in enumerate(stats.get("top_tracks") or [], start=1)]
    if stats.get("top_artist"):
        lines.append(("Ton artiste", clean_text(stats["top_artist"])))
    return Layout(
        "Tu as lancé",
        fmt(stats.get("tracks", 0)),
        "morceaux",
        lines,
        _rank(stats, "tracks"),
        since="derniers morceaux connus",
    )


def _coins(stats: dict, ctx: CardContext) -> Layout:
    lines = []
    if stats.get("bets"):
        lines.append(("Paris placés", fmt(stats["bets"])))
        if (stats.get("best_win") or 0) > 0:
            lines.append(("Ton plus gros gain", f"+{fmt(stats['best_win'])} pièces"))
        if (stats.get("worst_loss") or 0) < 0:
            lines.append(("Ton pire pari", f"{fmt(stats['worst_loss'])} pièces"))
    if stats.get("claims"):
        lines.append(("Jours de claim", fmt(stats["claims"])))
    return Layout(
        "Ton record de floshcoins",
        fmt(stats.get("max_balance", 0)),
        "pièces",
        lines,
        since="depuis juillet",
    )


def _games(stats: dict, ctx: CardContext) -> Layout:
    lines = []
    if stats.get("loldle_wins"):
        lines.append(("Meilleure série", f"{stats.get('loldle_best_streak', 0)} jours"))
        lines.append(("Essais en moyenne", f"{stats.get('loldle_avg_tries', 0):.1f}".replace(".", ",")))
    if stats.get("customs_played"):
        lines.append(("Customs joués", fmt(stats["customs_played"])))
    if stats.get("customs_organised"):
        lines.append(("Customs organisés", fmt(stats["customs_organised"])))
    if stats.get("loldle_wins"):
        return Layout(
            "LoLdle trouvés",
            fmt(stats["loldle_wins"]),
            "champions",
            lines,
            _rank(stats, "loldle_wins"),
            since="depuis fin novembre",
        )
    return Layout("Les customs", fmt(stats.get("customs_played", 0)), "soirées", lines, since="depuis fin novembre")


def _title(stats: dict, ctx: CardContext) -> Layout:
    archetype = rules.BY_KEY.get(stats.get("archetype", ""), rules.QUIET)
    return Layout("Ton titre de l'année", archetype.title, "", [("", archetype.phrase)])


def _recap(stats: dict, ctx: CardContext) -> Layout:
    archetype = rules.BY_KEY.get(stats.get("archetype", ""), rules.QUIET)
    lines = []
    if stats.get("messages"):
        lines.append(("Messages", fmt(stats["messages"])))
    if stats.get("voice_seconds"):
        lines.append(("Heures de vocal", hours(stats["voice_seconds"])))
    if (stats.get("tracks") or 0) >= MIN_TRACKS:
        lines.append(("Morceaux lancés", fmt(stats["tracks"])))
    if stats.get("max_balance"):
        lines.append(("Record de pièces", fmt(stats["max_balance"])))
    if stats.get("bets"):
        lines.append(("Paris placés", fmt(stats["bets"])))
    if stats.get("loldle_wins"):
        lines.append(("LoLdle trouvés", fmt(stats["loldle_wins"])))
    return Layout("Mon Wrapped 2026", clean_text(ctx.name) or "Moi", archetype.title, lines[:6], avatar=True, grid=True)


BUILDERS: dict[str, Callable[[dict, CardContext], Layout]] = {
    "intro": _intro,
    "messages": _messages,
    "voice": _voice,
    "music": _music,
    "coins": _coins,
    "games": _games,
    "title": _title,
    "recap": _recap,
}


def _gradient(top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    column = Image.new("RGB", (1, HEIGHT))
    for y in range(HEIGHT):
        t = y / (HEIGHT - 1)
        column.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom, strict=True)))
    return column.resize((WIDTH, HEIGHT))


def _fit(draw: ImageDraw.ImageDraw, text: str, size: int, bold: bool, width: int = WIDTH - 2 * MARGIN):
    """Shrink until it fits, then cut with an ellipsis if even the smallest size is too wide."""
    while size > 28 and draw.textlength(text, font=font(size, bold)) > width:
        size -= 4
    f = font(size, bold)
    if draw.textlength(text, font=f) > width:
        while text and draw.textlength(text + "…", font=f) > width:
            text = text[:-1]
        text += "…"
    return text, f


def _draw(layout: Layout, palette: str, ctx: CardContext, index: int, total: int) -> bytes:
    image = _gradient(*PALETTES[palette]).convert("RGBA")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    header = f"WRAPPED {rules.YEAR}"
    guild = clean_text(ctx.guild_name)
    draw.text((MARGIN, MARGIN), header, fill=TEXT, font=font(34, True))
    if guild:
        text, f = _fit(draw, guild, 30, False, WIDTH // 2)
        draw.text((WIDTH - MARGIN, MARGIN + 4), text, fill=MUTED, font=f, anchor="ra")

    y = 230
    if layout.avatar:
        image.alpha_composite(_avatar_image(ctx.avatar, 240, clean_text(ctx.name) or "?"), ((WIDTH - 240) // 2, 170))
        y = 460

    text, f = _fit(draw, layout.kicker, 56, True)
    draw.text((MARGIN, y), text, fill=TEXT, font=f)
    y += 100
    if layout.big:
        text, f = _fit(draw, layout.big, 170, True)
        draw.text((MARGIN, y), text, fill=TEXT, font=f)
        y += f.size + 30 if isinstance(f, ImageFont.FreeTypeFont) else 200
    if layout.unit:
        text, f = _fit(draw, layout.unit, 52, False)
        draw.text((MARGIN, y), text, fill=MUTED, font=f)
        y += 90
    if layout.badge:
        f = font(36, True)
        w = draw.textlength(layout.badge, font=f)
        draw.rounded_rectangle((MARGIN, y, MARGIN + w + 48, y + 66), radius=33, fill=(255, 255, 255, 60))
        draw.text((MARGIN + 24, y + 33), layout.badge, fill=TEXT, font=f, anchor="lm")
        y += 100

    if layout.avatar:
        y += 20
    else:  # anchored to the bottom: few lines sit low, many lines start right under the badge
        block = sum(110 if label else 64 for label, _ in layout.lines)
        y = max(y + 20, HEIGHT - FOOTER_ROOM - block)
    if layout.grid:
        column = (WIDTH - 2 * MARGIN) // 2
        for i, (label, value) in enumerate(layout.lines):
            x, row_y = MARGIN + (i % 2) * column, y + (i // 2) * 120
            draw.text((x, row_y), label, fill=MUTED, font=font(32))
            text, f = _fit(draw, value, 48, True, column - 20)
            draw.text((x, row_y + 40), text, fill=TEXT, font=f)
        lines: list[tuple[str, str]] = []
    else:
        lines = layout.lines
    for label, value in lines:
        if y > HEIGHT - FOOTER_ROOM - (110 if label else 64):
            break
        if label:
            draw.text((MARGIN, y), label, fill=MUTED, font=font(32))
            text, f = _fit(draw, value, 44, True)
            draw.text((MARGIN, y + 40), text, fill=TEXT, font=f)
            y += 110
        else:
            text, f = _fit(draw, value, 44, False)
            draw.text((MARGIN, y), text, fill=TEXT, font=f)
            y += 64

    footer = layout.since or ""
    if footer:
        draw.text((MARGIN, HEIGHT - MARGIN), footer, fill=MUTED, font=font(28), anchor="ls")
    if total > 1:
        draw.text((WIDTH - MARGIN, HEIGHT - MARGIN), f"{index} / {total}", fill=MUTED, font=font(28, True), anchor="rs")

    image.alpha_composite(overlay)
    out = io.BytesIO()
    image.convert("RGB").save(out, "PNG")
    return out.getvalue()


def render_card(key: str, stats: dict, ctx: CardContext, index: int, total: int) -> bytes:
    return _draw(BUILDERS[key](stats, ctx), key, ctx, index, total)


def render_server(summary: dict, ctx: CardContext) -> bytes:
    totals = summary.get("totals", {})
    lines = [
        ("Messages", fmt(totals.get("messages", 0))),
        ("Heures de vocal", hours(totals.get("voice_seconds", 0))),
    ]
    if summary.get("top_track"):
        title, author, n = summary["top_track"]
        lines.append(("Morceau de l'année", clean_text(f"{title} · {author or '?'} ({n}×)")))
    podium = summary.get("podiums", {}).get("voice_seconds") or []
    if podium:
        names = ", ".join(clean_text(ctx.names.get(uid, "?")) or "?" for uid, _ in podium)
        lines.append(("Podium du vocal", names))
    podium = summary.get("podiums", {}).get("messages") or []
    if podium:
        names = ", ".join(clean_text(ctx.names.get(uid, "?")) or "?" for uid, _ in podium)
        lines.append(("Podium du chat", names))
    channel = ctx.channels.get(summary.get("top_channel_id") or 0)
    if channel:
        lines.append(("Salon le plus actif", "#" + clean_text(channel)))
    layout = Layout(
        "Le serveur en 2026",
        fmt(summary.get("members", 0)),
        "membres actifs",
        lines,
    )
    return _draw(layout, "server", ctx, 1, 1)

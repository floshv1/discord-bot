"""What a member wears on their profile, and how it resolves to colours and shapes.

`ProfileStyle` holds catalogue keys (`bg:ocean`, `frame:neon`, `title:stratege`, `color:menthe`,
`accent:menthe`) or `splash:<champion id>` for a background from the LoLdle collection. A key that is
no longer in the catalogue resolves to the default: an item retired after being sold must never
break a profile.
"""

from __future__ import annotations

from dataclasses import dataclass

from bot import render
from bot.cogs.shop import catalog
from bot.cogs.shop.catalog import RGB, FrameStyle

DEFAULT_TOP: RGB = (24, 22, 40)
DEFAULT_BOTTOM: RGB = (12, 12, 18)
DEFAULT_ACCENT: RGB = (150, 110, 255)


@dataclass(frozen=True)
class ProfileStyle:
    background: str | None = None
    frame: str | None = None
    title: str | None = None
    color: str | None = None
    accent: str | None = None
    badges: tuple[str, ...] = ()
    custom_title: str | None = None  # text of `title:perso`, read with the style, never stored in it


DEFAULT = ProfileStyle()


@dataclass(frozen=True)
class Resolved:
    top: RGB = DEFAULT_TOP
    bottom: RGB = DEFAULT_BOTTOM
    splash_champion: str | None = None
    scene: str | None = None  # a limited-edition background drawn by the bot
    frame: FrameStyle | None = None
    title: str | None = None
    name_color: RGB | None = None
    accent: RGB = DEFAULT_ACCENT


DEFAULT_RESOLVED = Resolved()


def _slug(key: str | None, prefix: str) -> str | None:
    if not key or not key.startswith(prefix + ":"):
        return None
    return key[len(prefix) + 1 :]


def name_color(key: str | None) -> RGB | None:
    for prefix, table in (("color", catalog.COLORS), ("color_premium", catalog.PREMIUM_COLORS)):
        slug = _slug(key, prefix)
        if slug in table:
            return table[slug][1]
    return None


def _title(style: ProfileStyle) -> str | None:
    if style.title == catalog.CUSTOM_TITLE:
        return render.clean_text(style.custom_title or "") or None
    return catalog.TITLES.get(_slug(style.title, "title") or "")


def resolve(style: ProfileStyle) -> Resolved:
    top, bottom, splash = DEFAULT_TOP, DEFAULT_BOTTOM, None
    bg = _slug(style.background, "bg")
    if bg in catalog.BACKGROUNDS:
        _, top, bottom = catalog.BACKGROUNDS[bg]
    else:
        splash = _slug(style.background, "splash") or None
    accent = _slug(style.accent, "accent")
    return Resolved(
        top=top,
        bottom=bottom,
        splash_champion=splash,
        scene=catalog.SCENES.get(bg or ""),
        frame=catalog.FRAMES.get(_slug(style.frame, "frame") or ""),
        title=_title(style),
        name_color=name_color(style.color),
        accent=catalog.ACCENTS[accent][1] if accent in catalog.ACCENTS else DEFAULT_ACCENT,
    )

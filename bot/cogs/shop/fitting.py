"""The fitting room and the catalogue pages, as pure functions the views only display.

A trial is a `ProfileStyle`: choosing in the menus changes it and debits nothing. `summarize` says
what the trial would cost given what the member owns; buying sends exactly `summary.buy`.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from bot.cogs.shop import catalog
from bot.cogs.shop.catalog import Category, Item
from bot.cogs.shop.style import ProfileStyle

NONE = "__none__"
OTHER_CHAMPION = "__other__"
PAGE_SIZE = 5
MAX_OPTIONS = 25  # Discord's limit for one select menu
RECENT_SPLASHES = 15  # 1 « Aucun » + 8 backgrounds + 15 splashes + « Autre champion… » = 25
SLOTS = ("background", "frame", "title", "color", "accent")
SLOT_LABELS = {"background": "Fond", "frame": "Cadre", "title": "Titre", "color": "Couleur", "accent": "Accent"}
# The fitting room only dresses the profile; badges have their own menu in /profil-modifier.
VISUAL_CATEGORIES: frozenset[Category] = frozenset({"couleur", "titre", "cadre", "fond", "accent"})


def coins(n: int) -> str:
    return f"{n:,}".replace(",", " ") + " 🪙"


@dataclass
class FittingState:
    trial: ProfileStyle
    owned: dict[str, int]
    collection: list[str]  # champion ids, most recent first
    balance: int
    image: bytes | None = None
    notice: str = ""
    badge_options: list[tuple[str, str]] = field(default_factory=list)  # (label, value) the member may wear
    badge_slots: int = 3


@dataclass
class Summary:
    buy: list[Item] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)  # labels of chosen items already owned

    @property
    def total(self) -> int:
        return sum(item.price for item in self.buy)


def item_for(slot: str, value: str | None) -> Item | None:
    """The shop item a slot value needs, or None (nothing chosen, a free splash)."""
    if not value:
        return None
    if slot == "accent":
        return catalog.BY_KEY["accent"]
    return catalog.BY_KEY.get(value)


def _label(slot: str, item: Item) -> str:
    if item.key == "accent":
        return item.name
    return f"{SLOT_LABELS[slot]} {item.name}"


def summarize(trial: ProfileStyle, owned: Mapping[str, int]) -> Summary:
    owned = catalog.expand(owned)
    summary = Summary()
    for slot in SLOTS:
        item = item_for(slot, getattr(trial, slot))
        if item is None:
            continue
        if owned.get(item.key):
            summary.kept.append(_label(slot, item))
        elif item not in summary.buy:
            summary.buy.append(item)
    return summary


def summary_text(summary: Summary, balance: int) -> str:
    lines = []
    if summary.buy:
        lines.append("**À acheter** : " + " · ".join(f"{_name(i)} {coins(i.price)}" for i in summary.buy))
    if summary.kept:
        lines.append("**Déjà à toi** : " + " · ".join(summary.kept))
    if summary.buy:
        line = f"**Total** : {coins(summary.total)} (solde {coins(balance).removesuffix(' 🪙')})"
        if summary.total > balance:
            line += f" · il te manque {coins(summary.total - balance)}"
        lines.append(line)
    return "\n".join(lines) or "Choisis un fond, un cadre, un titre, une couleur ou un accent."


def _name(item: Item) -> str:
    slot = {"fond": "background", "cadre": "frame", "titre": "title", "couleur": "color", "accent": "accent"}
    return _label(slot.get(item.category, "frame"), item) if item.category in VISUAL_CATEGORIES else item.name


def gift_keys(trial: ProfileStyle, recipient_owned: Mapping[str, int]) -> list[str]:
    # A custom title is the giver's own text: it cannot be given.
    return [item.key for item in summarize(trial, recipient_owned).buy if not item.on_request]


def with_slot(trial: ProfileStyle, slot: str, value: str) -> ProfileStyle:
    return replace(trial, **{slot: None if value == NONE else value})


def _tag(item: Item, owned: Mapping[str, int]) -> str:
    return "possédé" if owned.get(item.key) else coins(item.price)


def slot_options(
    slot: str,
    owned: Mapping[str, int],
    collection: Sequence[str],
    current: str | None,
    *,
    owned_only: bool,
    today: dt.date | None = None,
    custom_title: str | None = None,
) -> list[tuple[str, str, bool]]:
    """(label, value, selected) for one menu of the fitting room."""
    today = today or catalog.paris_today()
    have = catalog.expand(owned)
    entries: list[tuple[str, str]] = []
    if slot == "background":
        for slug, (name, _, _) in catalog.BACKGROUNDS.items():
            entries.append((name, f"bg:{slug}"))
    elif slot == "frame":
        entries = [(style.name, f"frame:{slug}") for slug, style in catalog.FRAMES.items()]
    elif slot == "title":
        entries = [(text, f"title:{slug}") for slug, text in catalog.TITLES.items()]
        if custom_title and owned.get(catalog.CUSTOM_TITLE):  # only its owner, with the text they wrote
            entries.insert(0, (f"✍️ {custom_title}", catalog.CUSTOM_TITLE))
    elif slot == "color":
        entries = [(name, f"color:{slug}") for slug, (name, _) in catalog.COLORS.items()]
        entries += [
            (f"{name} (premium)", f"color_premium:{slug}") for slug, (name, _) in catalog.PREMIUM_COLORS.items()
        ]
    elif slot == "accent":
        entries = [(name, f"accent:{slug}") for slug, (name, _) in catalog.ACCENTS.items()]

    out: list[tuple[str, str, bool]] = [("Aucun", NONE, current is None)]
    for name, value in entries:
        item = item_for(slot, value)
        if item is None:
            continue
        if owned_only and not owned.get(item.key):
            continue
        if not catalog.on_sale(item, today) and not have.get(item.key):
            continue  # a past limited edition: only its owners still see it
        out.append((f"{name} · {_tag(item, owned)}", value, value == current))
    if slot == "background":
        # Discord caps a menu at 25: an edition background takes one splash's place.
        room = min(RECENT_SPLASHES, MAX_OPTIONS - len(out) - 1)
        recent = list(collection)[:room]
        if current and current.startswith("splash:") and current.removeprefix("splash:") not in recent:
            recent = [current.removeprefix("splash:"), *recent[: room - 1]]
        out += [(f"Splash {champ} · collection", f"splash:{champ}", f"splash:{champ}" == current) for champ in recent]
        if len(collection) > room:
            out.append(("Autre champion de ta collection…", OTHER_CHAMPION, False))
    return out[:MAX_OPTIONS]


def page_items(category: str, page: int, today: dt.date | None = None) -> tuple[list[Item], int]:
    """One page of a category; "edition" is the open limited edition. Off-sale editions never show."""
    today = today or catalog.paris_today()
    if category == "edition":
        edition = catalog.open_edition(today)
        items = catalog.edition_items(edition.key) if edition else []
    else:
        items = [
            item
            for item in catalog.in_category(category)  # type: ignore[arg-type]
            if catalog.on_sale(item, today) and not item.on_request
        ]
    pages = max(1, -(-len(items) // PAGE_SIZE))
    page = min(max(0, page), pages - 1)
    return items[page * PAGE_SIZE : (page + 1) * PAGE_SIZE], pages


def button_state(item: Item, owned: Mapping[str, int], balance: int) -> tuple[str, bool]:
    """(label, disabled) of an item's price button."""
    if item.kind == "permanent" and owned.get(item.key):
        return "Possédé", True
    if item.kind == "consumable" and owned.get(item.key, 0) >= item.max_stack:
        return "Réserve pleine", True
    needed = catalog.requires(item)
    if needed and not owned.get(needed):
        return coins(item.price), True
    return coins(item.price), item.price > balance


def missing(price: int, balance: int) -> str:
    return f"Il te manque {coins(price - balance)}" if price > balance else ""


def hint(item: Item, owned: Mapping[str, int], balance: int) -> str:
    """Why an item's button is greyed out, when its label does not say so."""
    if button_state(item, owned, balance)[0] != coins(item.price):
        return ""  # « Possédé », « Réserve pleine »
    needed = catalog.requires(item)
    if needed and not owned.get(needed):
        return "Il faut d'abord le 4e emplacement de badge"
    return missing(item.price, balance)


class RenderLimiter:
    """One fitting-room render every `every` seconds per member: rendering costs CPU."""

    def __init__(self, every: float) -> None:
        self.every = every
        self._last: dict[int, float] = {}

    def wait(self, user_id: int, *, now: float) -> float:
        last = self._last.get(user_id)
        if last is not None and now - last < self.every:
            return self.every - (now - last)
        self._last[user_id] = now
        return 0.0

    def forget(self, user_id: int) -> None:
        self._last.pop(user_id, None)

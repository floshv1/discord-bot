"""The shop catalogue: every item, its price and its look. Pure data, no Discord, no database.

Lists and prices come from the design (`docs/grande-maj/02-economie-niveaux-design.md` § 4 and § 11).
An item is identified by its key everywhere (inventory, ledger reason `shop:<key>`, equipped style),
so a key must never be renamed once sold: retire an item by removing it, the style code falls back.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal
from zoneinfo import ZoneInfo

RGB = tuple[int, int, int]
Category = Literal["couleur", "titre", "cadre", "fond", "accent", "badge", "conso", "pack"]
Kind = Literal["permanent", "consumable"]

CATEGORY_NAMES: dict[Category, str] = {
    "couleur": "Couleurs de pseudo",
    "titre": "Titres",
    "cadre": "Cadres",
    "fond": "Fonds",
    "accent": "Couleur d'accent",
    "badge": "Emplacements de badge",
    "conso": "Consommables",
    "pack": "Packs",
}
PREFIX_CATEGORY: dict[str, Category] = {
    "color": "couleur",
    "color_premium": "couleur",
    "title": "titre",
    "frame": "cadre",
    "bg": "fond",
    "accent": "accent",
    "badge_slot": "badge",
    "streak_freeze": "conso",
    "pack": "pack",
}


@dataclass(frozen=True)
class Item:
    key: str
    name: str
    category: Category
    price: int
    kind: Kind = "permanent"
    max_stack: int = 1
    description: str = ""
    grants: tuple[str, ...] = ()
    edition: str | None = None  # limited edition key: on sale only inside its window
    on_request: bool = False  # sold through a moderator-checked request, never by its price button


@dataclass(frozen=True)
class Edition:
    key: str
    name: str
    start: dt.date  # Paris dates, both included
    end: dt.date


@dataclass(frozen=True)
class FrameStyle:
    name: str
    colors: tuple[RGB, ...]  # drawn as a gradient ring, first colour at the top
    glow: bool
    effect: str | None = None  # limited editions: a drawn effect (render/editions.py) instead of the ring


def _hex(value: str) -> RGB:
    return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)


# Readable on Discord's dark theme (contrast ≥ 3:1 on #313338). No golden yellow (kept for rewards).
COLORS: dict[str, tuple[str, RGB]] = {
    "corail": ("Corail", _hex("#E8575A")),
    "orange": ("Orange", _hex("#F0913A")),
    "menthe": ("Menthe", _hex("#3ECF8E")),
    "turquoise": ("Turquoise", _hex("#2BC0C9")),
    "bleu_ciel": ("Bleu ciel", _hex("#4A9DF0")),
    "violet": ("Violet", _hex("#9B6CF0")),
    "rose": ("Rose", _hex("#EC6FB5")),
    "sable": ("Sable", _hex("#D9B98A")),
}
PREMIUM_COLORS: dict[str, tuple[str, RGB]] = {
    "lavande": ("Lavande glacée", _hex("#C7B8FF")),
    "peche": ("Pêche", _hex("#FFB38A")),
    "emeraude": ("Émeraude", _hex("#19A974")),
    "glacier": ("Glacier", _hex("#8FE3FF")),
}
ACCENTS: dict[str, tuple[str, RGB]] = dict(COLORS)

TITLES: dict[str, str] = {
    "legende_locale": "Légende locale",
    "ambianceur": "Ambianceur",
    "couche_tard": "Couche-tard",
    "tryhard": "Tryhard",
    "support_devoue": "Support dévoué",
    "jungler_fantome": "Jungler fantôme",
    "toujours_en_retard": "Toujours en retard",
    "stratege": "Stratège",
    "philosophe": "Philosophe",
    "mascotte": "Mascotte",
    "chef_orchestre": "Chef d'orchestre",
    "main_yasuo": "Main Yasuo",
}

FRAMES: dict[str, FrameStyle] = {
    "dore": FrameStyle("Doré", ((250, 215, 110), (196, 140, 30), (250, 215, 110)), False),
    "neon": FrameStyle("Néon", ((80, 240, 255), (200, 80, 255)), True),
    "givre": FrameStyle("Givré", ((235, 248, 255), (140, 200, 240), (235, 248, 255)), False),
    "braise": FrameStyle("Braise", ((255, 200, 60), (230, 70, 30)), True),
    "hextech": FrameStyle("Hextech", ((60, 200, 220), (200, 170, 90), (60, 200, 220)), False),
    "ombre": FrameStyle("Ombre", ((90, 80, 110), (20, 18, 28)), False),
}

BACKGROUNDS: dict[str, tuple[str, RGB, RGB]] = {
    "aube": ("Aube", (235, 140, 105), (90, 60, 140)),
    "ocean": ("Océan", (20, 110, 160), (8, 24, 60)),
    "foret": ("Forêt", (40, 120, 70), (10, 30, 22)),
    "crepuscule": ("Crépuscule", (190, 80, 120), (30, 20, 60)),
    "aurore": ("Aurore boréale", (40, 200, 150), (30, 30, 90)),
    "lave": ("Lave", (230, 90, 30), (40, 10, 10)),
    "minuit": ("Minuit", (30, 40, 90), (6, 8, 20)),
    "bonbon": ("Bonbon", (240, 120, 190), (70, 60, 170)),
}

_BASE_COLOR_KEYS = tuple(f"color:{slug}" for slug in COLORS)


# --- limited editions (design 02-lot3a § Éditions limitées) ---------------------------------------
# Every piece is dated and never sold again: next year's edition gets new keys. Add an edition here,
# with its frame, background and title below, before its window opens.
EDITIONS: dict[str, Edition] = {
    "lol2027": Edition("lol2027", "Nouvelle saison LoL 2027", dt.date(2027, 1, 15), dt.date(2027, 1, 29)),
}
FRAMES["lol2027"] = FrameStyle("Flammes de la saison", (_hex("#FF8C1A"), _hex("#FFD24A")), True, effect="flammes")
BACKGROUNDS["lol2027"] = ("Feu d'artifice", _hex("#1E1446"), _hex("#060A1E"))
# Background slug → scene drawn by render/editions.py (its colours stay as the fallback gradient).
SCENES: dict[str, str] = {"lol2027": "nouvel_an"}
TITLES["lol2027"] = "Saison 2027"
# A title whose text the member wrote (lot 3b): owned like an item, its text stored apart.
CUSTOM_TITLE = "title:perso"
EDITION_PRICES = {"frame": 3500, "bg": 2000, "title": 1500, "pack": 6000}
PARIS = ZoneInfo("Europe/Paris")


def _edition_items() -> list[Item]:
    items: list[Item] = []
    for key, edition in EDITIONS.items():
        pieces = [
            Item(f"frame:{key}", FRAMES[key].name, "cadre", EDITION_PRICES["frame"], edition=key),
            Item(f"bg:{key}", BACKGROUNDS[key][0], "fond", EDITION_PRICES["bg"], edition=key),
            Item(f"title:{key}", TITLES[key], "titre", EDITION_PRICES["title"], edition=key),
        ]
        pack = Item(
            f"pack:{key}",
            f"Pack {edition.name}",
            "pack",
            EDITION_PRICES["pack"],
            description="Le cadre, le fond et le titre de l'édition.",
            grants=tuple(p.key for p in pieces),
            edition=key,
        )
        items += [*pieces, pack]
    return items


def _items() -> tuple[Item, ...]:
    items: list[Item] = []
    for slug, (name, _) in COLORS.items():
        items.append(
            Item(
                f"color:{slug}",
                name,
                "couleur",
                2000,
                description="Débloque les 8 couleurs de base.",
                grants=_BASE_COLOR_KEYS,
            )  # fmt: skip
        )
    for slug, (name, _) in PREMIUM_COLORS.items():
        items.append(
            Item(
                f"color_premium:{slug}",
                name,
                "couleur",
                6000,
                description="Teinte rare, donne aussi les 8 couleurs de base.",
                grants=_BASE_COLOR_KEYS,
            )  # fmt: skip
        )
    items += [Item(f"title:{slug}", text, "titre", 1000) for slug, text in TITLES.items() if slug not in EDITIONS]
    items += [Item(f"frame:{slug}", st.name, "cadre", 3000) for slug, st in FRAMES.items() if slug not in EDITIONS]
    items += [
        Item(f"bg:{slug}", name, "fond", 1500) for slug, (name, _, _) in BACKGROUNDS.items() if slug not in EDITIONS
    ]
    items += [
        Item("accent", "Couleur d'accent", "accent", 800, description="Choisis ensuite librement parmi 8 teintes."),
        Item("badge_slot:4", "4e emplacement de badge", "badge", 1500),
        Item("badge_slot:5", "5e emplacement de badge", "badge", 3000, description="Il faut le 4e emplacement."),
        Item(
            "streak_freeze",
            "Gel de série LoLdle",
            "conso",
            800,
            kind="consumable",
            max_stack=3,
            description="Sauve ta série un jour sans victoire. 3 au plus en réserve.",
        ),
    ]
    items += _edition_items()
    items.append(Item(CUSTOM_TITLE, "Titre perso", "titre", 8000, description="Ton texte, validé par un modo.",
                      on_request=True))  # fmt: skip
    return tuple(items)


ITEMS: tuple[Item, ...] = _items()
BY_KEY: dict[str, Item] = {item.key: item for item in ITEMS}
_REQUIRES = {"badge_slot:5": "badge_slot:4"}


def in_category(category: Category) -> list[Item]:
    return [item for item in ITEMS if item.category == category]


def requires(item: Item) -> str | None:
    """The key that must already be owned before this item can be bought."""
    return _REQUIRES.get(item.key)


def expand(rows: Mapping[str, int]) -> dict[str, int]:
    """Inventory with what each item grants (a base colour gives the eight, a premium one too)."""
    out = {key: qty for key, qty in rows.items() if qty > 0}
    for key in list(out):
        item = BY_KEY.get(key)
        for granted in item.grants if item else ():
            out.setdefault(granted, 1)
    return out


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def paris_today() -> dt.date:
    """Edition windows are Paris dates: 30/01 starts at midnight in Paris, not in UTC."""
    return _now().astimezone(PARIS).date()


def on_sale(item: Item, today: dt.date) -> bool:
    if item.edition is None:
        return True
    edition = EDITIONS.get(item.edition)
    return edition is not None and edition.start <= today <= edition.end


def open_edition(today: dt.date) -> Edition | None:
    return next((e for e in EDITIONS.values() if e.start <= today <= e.end), None)


def edition_items(key: str) -> list[Item]:
    """The frame, background and title of an edition, then its pack."""
    return [item for item in ITEMS if item.edition == key]


def regular(table: Mapping[str, object]) -> dict:
    """A cosmetics table (FRAMES, BACKGROUNDS, TITLES) without its limited-edition entries."""
    return {slug: value for slug, value in table.items() if slug not in EDITIONS}

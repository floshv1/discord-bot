"""The shop catalogue: every item, its price and its look. Pure data, no Discord, no database.

Lists and prices come from the design (`docs/grande-maj/02-economie-niveaux-design.md` § 4 and § 11).
An item is identified by its key everywhere (inventory, ledger reason `shop:<key>`, equipped style),
so a key must never be renamed once sold: retire an item by removing it, the style code falls back.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

RGB = tuple[int, int, int]
Category = Literal["couleur", "titre", "cadre", "fond", "accent", "badge", "conso"]
Kind = Literal["permanent", "consumable"]

CATEGORY_NAMES: dict[Category, str] = {
    "couleur": "Couleurs de pseudo",
    "titre": "Titres",
    "cadre": "Cadres",
    "fond": "Fonds",
    "accent": "Couleur d'accent",
    "badge": "Emplacements de badge",
    "conso": "Consommables",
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


@dataclass(frozen=True)
class FrameStyle:
    name: str
    colors: tuple[RGB, ...]  # drawn as a gradient ring, first colour at the top
    glow: bool


def _hex(value: str) -> RGB:
    return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)


# Readable on Discord's dark theme (contrast ≥ 3:1 on #313338). No golden yellow: reserved for
# the « Or du serveur » auction (lot 3).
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
    items += [Item(f"title:{slug}", text, "titre", 1000) for slug, text in TITLES.items()]
    items += [Item(f"frame:{slug}", style.name, "cadre", 3000) for slug, style in FRAMES.items()]
    items += [Item(f"bg:{slug}", name, "fond", 1500) for slug, (name, _, _) in BACKGROUNDS.items()]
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

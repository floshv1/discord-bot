"""Customs buttons and pickers.

Card buttons are one `DynamicItem` that decodes its custom id from `customs:<action>:<id>[:<arg>]`
and hands the click to `CustomsCog.handle` — one registration routes every card, including
cards posted before a restart (per-row views don't scale). Pickers are ephemeral and
keep a timeout.
"""

from __future__ import annotations

import random
import re
from collections.abc import Awaitable, Callable

import discord

from bot.cogs.customs.lolamis import Person
from bot.cogs.customs.rules import FORMATS

TEMPLATE = r"customs:(?P<action>[a-z]+):(?P<cid>\d+)(?::(?P<arg>\d+))?"
NOT_LISTED = "not_listed"
PAGE = 24  # 25 options per select, one kept for « Je ne suis pas dans la liste »


class CustomButton(discord.ui.DynamicItem[discord.ui.Button], template=TEMPLATE):
    def __init__(
        self,
        action: str,
        cid: int,
        arg: int | None = None,
        *,
        label: str = "…",
        style: discord.ButtonStyle = discord.ButtonStyle.secondary,
        emoji: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(
            discord.ui.Button(
                label=label, style=style, emoji=emoji, disabled=disabled, custom_id=self.make_id(action, cid, arg)
            )
        )
        self.action, self.cid, self.arg = action, cid, arg

    @staticmethod
    def make_id(action: str, cid: int, arg: int | None = None) -> str:
        return f"customs:{action}:{cid}" + (f":{arg}" if arg is not None else "")

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str]
    ) -> CustomButton:
        arg = int(match["arg"]) if match["arg"] else None
        return cls(match["action"], int(match["cid"]), arg, label=item.label or "…", style=item.style)

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("CustomsCog")  # type: ignore[attr-defined]
        if cog is None:
            await interaction.response.send_message("Les customs ne sont pas disponibles.", ephemeral=True)
            return
        await cog.handle(interaction, self.action, self.cid, self.arg)


def card_view(buttons: list[CustomButton]) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for b in buttons[:25]:
        view.add_item(b)
    return view


OnPick = Callable[[discord.Interaction, int | str], Awaitable[None]]


class PersonPicker(discord.ui.View):
    """Choose a lol-amis player, 24 at a time, optionally with « Je ne suis pas dans la liste »."""

    def __init__(
        self,
        persons: list[Person],
        on_pick: OnPick,
        *,
        placeholder: str,
        allow_new: bool,
        notes: dict[int, str] | None = None,
    ) -> None:
        super().__init__(timeout=180)
        self.persons, self.on_pick, self.placeholder, self.allow_new = persons, on_pick, placeholder, allow_new
        self.notes = notes or {}  # shown under a name instead of the rank
        self.page = 0
        self._draw()

    def _draw(self) -> None:
        self.clear_items()
        chunk = self.persons[self.page * PAGE : (self.page + 1) * PAGE]
        options = [
            discord.SelectOption(
                label=p.name[:100], value=str(p.id), description=(self.notes.get(p.id) or p.rank_label or None)
            )
            for p in chunk
        ]
        if self.allow_new:
            options.append(discord.SelectOption(label="Je ne suis pas dans la liste", value=NOT_LISTED, emoji="➕"))
        if options:
            select = discord.ui.Select(placeholder=self.placeholder, options=options)
            select.callback = self._picked
            self.add_item(select)
        if len(self.persons) > PAGE:
            for label, delta in (("◀", -1), ("▶", 1)):
                b = discord.ui.Button(label=label, style=discord.ButtonStyle.secondary)
                b.callback = self._pager(delta)
                self.add_item(b)

    def _pager(self, delta: int):
        async def turn(interaction: discord.Interaction) -> None:
            last = (len(self.persons) - 1) // PAGE
            self.page = max(0, min(last, self.page + delta))
            self._draw()
            await interaction.response.edit_message(view=self)

        return turn

    async def _picked(self, interaction: discord.Interaction) -> None:
        value = interaction.data["values"][0]  # type: ignore[index]
        await self.on_pick(interaction, value if value == NOT_LISTED else int(value))


Options = list[tuple[int, str]]
OnPair = Callable[[discord.Interaction, int, int], Awaitable[None]]


class PairPicker(discord.ui.View):
    """Two selects; `on_pick(interaction, a, b)` runs once both are chosen. A single option is preselected:
    Discord sends nothing when a member picks what is already the only choice."""

    def __init__(self, first: tuple[str, Options], second: tuple[str, Options], on_pick: OnPair) -> None:
        super().__init__(timeout=180)
        self.on_pick = on_pick
        self.a: int | None = None
        self.b: int | None = None
        for attr, (placeholder, options) in (("a", first), ("b", second)):
            only = len(options) == 1
            if only:
                setattr(self, attr, options[0][0])
            select = discord.ui.Select(
                placeholder=placeholder,
                options=[discord.SelectOption(label=n[:100], value=str(v), default=only) for v, n in options],
            )
            select.callback = self._chosen(attr)
            self.add_item(select)

    def _chosen(self, attr: str):
        async def chosen(interaction: discord.Interaction) -> None:
            setattr(self, attr, int(interaction.data["values"][0]))  # type: ignore[index]
            if self.a is not None and self.b is not None:
                await self.on_pick(interaction, self.a, self.b)
            else:
                await interaction.response.defer()

        return chosen


class SwapPicker(PairPicker):
    """Two of the ten players of the current game."""

    def __init__(self, players: Options, on_swap: OnPair) -> None:
        super().__init__(("Joueur 1", players), ("Joueur 2", players), on_swap)


class CaptainsPicker(PairPicker):
    """The two captains, chosen or drawn among `drawable` (members who can press the button)."""

    def __init__(self, players: Options, drawable: list[int], on_pick: OnPair) -> None:
        super().__init__(("Capitaine bleu", players), ("Capitaine rouge", players), on_pick)
        pool = drawable if len(drawable) >= 2 else [pid for pid, _ in players]
        button = discord.ui.Button(label="Tirer au sort", emoji="🎲")

        async def draw(interaction: discord.Interaction) -> None:
            await self.on_pick(interaction, *random.sample(pool, 2))

        button.callback = draw
        self.add_item(button)


class FormatPicker(discord.ui.View):
    def __init__(self, formats: list[str], on_pick: Callable[[discord.Interaction, str], Awaitable[None]]) -> None:
        super().__init__(timeout=180)
        self.formats, self.on_pick = formats, on_pick
        for key in formats:
            emoji, name, _ = FORMATS[key]
            button = discord.ui.Button(label=name, emoji=emoji)
            button.callback = self._chosen(key)
            self.add_item(button)

    def _chosen(self, key: str):
        async def chosen(interaction: discord.Interaction) -> None:
            await self.on_pick(interaction, key)

        return chosen

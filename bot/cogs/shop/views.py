"""/boutique and the fitting room, in Discord's v2 components (discord.py 2.7 `LayoutView`).

The views hold the state and draw it; everything that touches the database or Discord roles comes
in through callbacks (`FittingActions`, `open_fitting`, `buy`), so the tests drive them with mocks.
Both views are ephemeral and answer only the member who opened them.
"""

from __future__ import annotations

import asyncio
import dataclasses
import io
import time
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

import discord
from loguru import logger

from bot.cogs.shop import catalog, fitting, requests_ui
from bot.cogs.shop.catalog import Item
from bot.cogs.shop.fitting import FittingState
from bot.cogs.shop.service import CheckoutResult, expand
from bot.cogs.shop.style import ProfileStyle

TIMEOUT = 14 * 60  # an interaction token dies at 15 minutes
IMAGE = "cabine.png"
DRAWING = "⏳ Aperçu en cours…"
REFUSALS = {
    "funds": "Il te manque des pièces.",
    "owned": "Tu as déjà cet objet (ou il l'a déjà).",
    "requires": "Il faut d'abord le 4e emplacement de badge.",
    "stack": "Ta réserve est pleine.",
    "closed": "La boutique ouvre avec la grande mise à jour.",
    "invalid": "Achat impossible.",
    "delivery": "Je n'arrive pas à te donner ce rôle, préviens un admin. Tu n'as rien payé.",
    "unavailable": "⏳ Cette édition limitée n'est plus en vente.",
    "request": "Le titre perso ne s'achète pas ici : demande-le dans « ✍️ Sur demande ».",
}


class FittingActions(Protocol):
    async def render(self, style: ProfileStyle) -> bytes: ...
    async def buy(self, keys: list[str], trial: ProfileStyle) -> CheckoutResult: ...
    async def apply(self, style: ProfileStyle) -> None: ...
    async def gift(self, recipient_id: int, trial: ProfileStyle) -> CheckoutResult: ...


def _owned_after(owned: dict[str, int], keys: list[str]) -> dict[str, int]:
    out = dict(owned)
    for key in keys:
        out[key] = out.get(key, 0) + 1
    return expand(out)


class _SlotSelect(discord.ui.Select):
    def __init__(self, room: FittingRoomView, slot: str) -> None:
        state = room.state
        options = [
            discord.SelectOption(label=label[:100], value=value, default=selected)
            for label, value, selected in fitting.slot_options(
                slot,
                state.owned,
                state.collection,
                getattr(state.trial, slot),
                owned_only=room.owned_only,
                custom_title=state.trial.custom_title,
            )
        ]
        super().__init__(placeholder=fitting.SLOT_LABELS[slot], options=options, min_values=1, max_values=1)
        self.room, self.slot = room, slot

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.room.on_select(interaction, self.slot, self.values[0])


class _BadgeSelect(discord.ui.Select):
    def __init__(self, room: FittingRoomView) -> None:
        state = room.state
        chosen = set(state.trial.badges)
        options = [
            discord.SelectOption(label=label[:100], value=value, default=value in chosen)
            for label, value in state.badge_options[: fitting.MAX_OPTIONS]
        ]
        super().__init__(
            placeholder=f"Badges ({state.badge_slots} emplacements)",
            options=options,
            min_values=0,
            max_values=min(state.badge_slots, len(options)),
        )
        self.room = room

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.room.on_badges(interaction, list(self.values))


class _ChampionModal(discord.ui.Modal, title="Fond : un champion de ta collection"):
    name = discord.ui.TextInput(label="Nom du champion", max_length=40)

    def __init__(self, room: FittingRoomView) -> None:
        super().__init__()
        self.room = room

    async def on_submit(self, interaction: discord.Interaction) -> None:
        wanted = str(self.name.value).strip().lower().replace(" ", "").replace("'", "")
        match = next((c for c in self.room.state.collection if c.lower() == wanted), None)
        if match is None:
            await interaction.response.send_message("Ce champion n'est pas dans ta collection.", ephemeral=True)
            return
        await self.room.on_select(interaction, "background", f"splash:{match}")


class _GiftPicker(discord.ui.UserSelect):
    def __init__(self, room: FittingRoomView) -> None:
        super().__init__(placeholder="À qui offrir ces objets ?", min_values=1, max_values=1)
        self.room = room

    async def callback(self, interaction: discord.Interaction) -> None:
        target = self.values[0]
        if getattr(target, "bot", False):
            await interaction.response.send_message("On n'offre rien aux bots.", ephemeral=True)
            return
        await self.room.on_gift(interaction, recipient_id=target.id)


class FittingRoomView(discord.ui.LayoutView):
    def __init__(
        self,
        *,
        owner_id: int,
        state: FittingState,
        actions: FittingActions | Any,
        owned_only: bool = False,
        limiter: fitting.RenderLimiter,
    ) -> None:
        super().__init__(timeout=TIMEOUT)
        self.owner_id, self.state, self.actions = owner_id, state, actions
        self.owned_only, self.limiter = owned_only, limiter
        self.picking_gift = False
        self.preview_failed = False
        self._choice = 0  # counts the choices, so that only the last one is drawn
        self._build()

    # --- drawing -------------------------------------------------------------

    def _build(self) -> None:
        self.clear_items()
        summary = fitting.summarize(self.state.trial, self.state.owned)
        title = "## 🪞 Modifier mon profil" if self.owned_only else "## 🪞 Cabine d'essayage"
        parts: list[discord.ui.Item] = [discord.ui.TextDisplay(title)]
        if self.state.image is not None:
            parts.append(discord.ui.MediaGallery(discord.MediaGalleryItem(f"attachment://{IMAGE}")))
        text = fitting.summary_text(summary, self.state.balance)
        if self.state.notice:
            text = f"{self.state.notice}\n{text}"
        parts.append(discord.ui.TextDisplay(text))
        self.add_item(discord.ui.Container(*parts))
        for slot in fitting.SLOTS:
            self.add_item(discord.ui.ActionRow(_SlotSelect(self, slot)))
        if self.owned_only and self.state.badge_options:
            self.add_item(discord.ui.ActionRow(_BadgeSelect(self)))

        self.preview_button = discord.ui.Button(
            label="Réessayer l'aperçu", emoji="👀", style=discord.ButtonStyle.primary
        )
        self.preview_button.callback = self.on_preview
        self.buy_button = discord.ui.Button(
            label=f"Acheter le tout et appliquer ({fitting.coins(summary.total)})",
            style=discord.ButtonStyle.success,
            disabled=not summary.buy or summary.total > self.state.balance,
        )
        self.buy_button.callback = self.on_buy
        self.apply_button = discord.ui.Button(
            label="Appliquer", style=discord.ButtonStyle.secondary, disabled=bool(summary.buy)
        )
        self.apply_button.callback = self.on_apply
        self.gift_button = discord.ui.Button(label="Offrir…", emoji="🎁", disabled=not summary.buy)
        self.gift_button.callback = self.on_gift_button
        buttons = [self.apply_button] if self.owned_only else [self.buy_button, self.apply_button, self.gift_button]
        if self.preview_failed:
            buttons.insert(0, self.preview_button)
        self.add_item(discord.ui.ActionRow(*buttons))
        if self.picking_gift and not self.owned_only:
            self.add_item(discord.ui.ActionRow(_GiftPicker(self)))

    def _files(self) -> list[discord.File]:
        if self.state.image is None:
            return []
        return [discord.File(io.BytesIO(self.state.image), filename=IMAGE)]

    async def _refresh(self, interaction: discord.Interaction) -> None:
        self._build()
        if interaction.response.is_done():
            await interaction.edit_original_response(view=self, attachments=self._files())
        else:
            await interaction.response.edit_message(view=self, attachments=self._files())

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.owner_id

    # --- actions -------------------------------------------------------------

    async def on_select(self, interaction: discord.Interaction, slot: str, value: str) -> None:
        if value == fitting.OTHER_CHAMPION:
            await interaction.response.send_modal(_ChampionModal(self))
            return
        self.state.trial = fitting.with_slot(self.state.trial, slot, value)
        await self._show_choice(interaction)

    async def on_badges(self, interaction: discord.Interaction, values: list[str]) -> None:
        self.state.trial = dataclasses.replace(self.state.trial, badges=tuple(values[: self.state.badge_slots]))
        await self._show_choice(interaction)

    async def _show_choice(self, interaction: discord.Interaction) -> None:
        """The menus and the price at once, the picture as soon as it is drawn."""
        self.state.image = None  # the old render no longer shows the choice
        self.state.notice = DRAWING
        self._choice += 1
        await self._refresh(interaction)
        await self.draw(interaction)

    async def draw(self, interaction: discord.Interaction) -> None:
        """Draw the current choice, at most once every few seconds per member. A newer choice takes over."""
        choice = self._choice
        while wait := self.limiter.wait(self.owner_id, now=time.monotonic()):
            await asyncio.sleep(wait)
            if choice != self._choice:
                return
        image = None
        try:
            image = await self.actions.render(self.state.trial)
        except Exception:
            logger.exception(f"Shop: could not draw the fitting room of {self.owner_id}")
        if choice != self._choice:
            return
        self.state.image, self.preview_failed = image, image is None
        if self.preview_failed:
            self.state.notice = "❌ Aperçu indisponible pour l'instant."
        elif self.state.notice == DRAWING:  # not over « Acheté »
            self.state.notice = ""
        try:
            await self._refresh(interaction)
        except discord.HTTPException as exc:  # the member closed it, or left it open too long
            logger.debug(f"Shop: fitting room gone before its picture: {exc}")

    async def on_preview(self, interaction: discord.Interaction) -> None:
        wait = self.limiter.wait(self.owner_id, now=time.monotonic())
        if wait:
            await interaction.response.send_message(f"Doucement, réessaie dans {int(wait) + 1} s.", ephemeral=True)
            return
        await interaction.response.defer()
        self.limiter.forget(self.owner_id)  # just checked: draw() counts this one
        await self.draw(interaction)

    async def on_buy(self, interaction: discord.Interaction) -> None:
        summary = fitting.summarize(self.state.trial, self.state.owned)
        if not summary.buy:
            return await self.on_apply(interaction)
        await interaction.response.defer()
        keys = [item.key for item in summary.buy]
        result = await self.actions.buy(keys, self.state.trial)
        if not result.ok:
            self.state.notice = "❌ " + REFUSALS.get(result.reason, "Achat impossible.")
            await self._refresh(interaction)
            return
        self.state.owned = _owned_after(self.state.owned, keys)
        self.state.balance = result.balance
        await self.actions.apply(self.state.trial)
        self.state.notice = f"✅ Acheté ({fitting.coins(result.total)}) et appliqué sur ton profil."
        await self._refresh(interaction)

    async def on_apply(self, interaction: discord.Interaction) -> None:
        if not interaction.response.is_done():
            await interaction.response.defer()
        try:
            await self.actions.apply(self.state.trial)
            self.state.notice = "✅ Appliqué sur ton profil."
        except ValueError as exc:
            self.state.notice = f"❌ {exc}"
        await self._refresh(interaction)

    async def on_gift_button(self, interaction: discord.Interaction) -> None:
        self.picking_gift = True
        await self._refresh(interaction)

    async def on_gift(self, interaction: discord.Interaction, *, recipient_id: int) -> None:
        if not interaction.response.is_done():
            await interaction.response.defer()
        result = await self.actions.gift(recipient_id, self.state.trial)
        self.picking_gift = False
        if result.ok:
            self.state.balance = result.balance
            self.state.notice = f"🎁 Offert à <@{recipient_id}> ({fitting.coins(result.total)})."
        else:
            self.state.notice = "❌ " + REFUSALS.get(result.reason, "Cadeau impossible.")
        await self._refresh(interaction)


OpenFitting = Callable[[discord.Interaction, str | None], Awaitable[None]]
Buy = Callable[[discord.Interaction, Item], Awaitable[CheckoutResult]]
Ask = Callable[[discord.Interaction, str], Awaitable[None]]
Reload = Callable[[], Awaitable[tuple[dict[str, int], int]]]  # what the member owns, their balance


class ShopView(discord.ui.LayoutView):
    """The catalogue: a category menu, five items per page, each with its price button."""

    def __init__(
        self,
        *,
        owner_id: int,
        owned: dict[str, int],
        balance: int,
        open_fitting: OpenFitting,
        buy: Buy,
        category: str = "couleur",
        ask: Ask | None = None,
        reload: Reload | None = None,
    ) -> None:
        super().__init__(timeout=TIMEOUT)
        self.owner_id, self.owned, self.balance = owner_id, owned, balance
        self.open_fitting, self.buy = open_fitting, buy
        self.reload = reload
        self.ask = ask  # None: no staff channel, so no « Sur demande » page
        self.category: str = category
        self.page = 0
        self.confirm: str | None = None
        self.notice = ""
        self._build()

    def _build(self) -> None:
        self.clear_items()
        on_request = self.category == requests_ui.CATEGORY and self.ask is not None
        items, pages = ([], 1) if on_request else fitting.page_items(self.category, self.page)
        header = f"## 🛒 Boutique\nSolde : **{fitting.coins(self.balance)}**"
        if self.notice:
            header += f"\n{self.notice}"
        parts: list[discord.ui.Item] = [discord.ui.TextDisplay(header)]
        options = [
            discord.SelectOption(label=name, value=cat, default=cat == self.category)
            for cat, name in catalog.CATEGORY_NAMES.items()
            if cat != "pack"  # packs are sold inside their edition
        ]
        edition = catalog.open_edition(catalog.paris_today())
        if edition is not None:
            label = f"⏳ Édition limitée · jusqu'au {edition.end:%d/%m}"
            options.insert(0, discord.SelectOption(label=label, value="edition", default=self.category == "edition"))
        if self.ask is not None:
            options.append(
                discord.SelectOption(label=requests_ui.CATEGORY_LABEL, value=requests_ui.CATEGORY, default=on_request)
            )
        select = discord.ui.Select(placeholder="Catégorie", options=options)
        select.callback = self._on_category
        parts.append(discord.ui.ActionRow(select))
        for item in items:
            label, disabled = fitting.button_state(item, self.owned, self.balance)
            if self.confirm == item.key:
                label = f"Confirmer {fitting.coins(item.price)}"
            button = discord.ui.Button(
                label=label,
                custom_id=f"item:{item.key}",
                disabled=disabled,
                style=discord.ButtonStyle.success if self.confirm == item.key else discord.ButtonStyle.secondary,
            )
            button.callback = self._item_callback(item)
            text = f"**{item.name}**" + (f"\n{item.description}" if item.description else "")
            if item.kind == "consumable" and self.owned.get(item.key):
                text += f"\nEn réserve : {self.owned[item.key]}"
            hint = fitting.hint(item, self.owned, self.balance)
            if hint:
                text += f"\n-# {hint}"
            parts.append(discord.ui.Section(discord.ui.TextDisplay(text), accessory=button))
        if on_request:
            parts.extend(self._request_sections())
        if pages > 1:
            parts.append(discord.ui.TextDisplay(f"-# Page {self.page + 1}/{pages}"))
        self.add_item(discord.ui.Container(*parts))

        prev = discord.ui.Button(label="◀", disabled=self.page == 0)
        prev.callback = self._page(-1)
        nxt = discord.ui.Button(label="▶", disabled=self.page >= pages - 1)
        nxt.callback = self._page(1)
        fit = discord.ui.Button(label="Cabine d'essayage", emoji="🪞", style=discord.ButtonStyle.primary)
        fit.callback = self._on_fitting
        mine = discord.ui.Button(label="Mes objets", emoji="🎒")
        mine.callback = self._on_mine
        self.add_item(discord.ui.ActionRow(prev, nxt, fit, mine))

    def _request_sections(self) -> list[discord.ui.Item]:
        sections: list[discord.ui.Item] = [
            discord.ui.TextDisplay(
                "-# Payé à la demande, validé par un modo. Refusé ou sans réponse sous 48 h : remboursé."
            )
        ]
        for kind, spec in requests_ui.KINDS.items():
            button = discord.ui.Button(
                label=f"Demander · {fitting.coins(spec.price)}",
                custom_id=f"ask:{kind}",
                disabled=self.balance < spec.price,
            )
            button.callback = self._ask_callback(kind)
            text = f"**{spec.emoji} {spec.name}**\n{spec.description}"
            hint = fitting.missing(spec.price, self.balance)
            if hint:
                text += f"\n-# {hint}"
            sections.append(discord.ui.Section(discord.ui.TextDisplay(text), accessory=button))
        return sections

    def _ask_callback(self, kind: str):
        async def clicked(interaction: discord.Interaction) -> None:
            assert self.ask is not None
            await self.ask(interaction, kind)

        return clicked

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.owner_id

    async def _redraw(self, interaction: discord.Interaction) -> None:
        if self.reload is not None:  # they may have spent coins elsewhere: fitting room, request, bet
            try:
                self.owned, self.balance = await self.reload()
            except Exception:
                logger.exception(f"Shop: could not read the balance of {self.owner_id} again")
        self._build()
        if interaction.response.is_done():
            await interaction.edit_original_response(view=self)
        else:
            await interaction.response.edit_message(view=self)

    async def _on_category(self, interaction: discord.Interaction) -> None:
        self.category = interaction.data["values"][0]  # type: ignore[index]
        self.page, self.confirm, self.notice = 0, None, ""
        await self._redraw(interaction)

    def _page(self, step: int):
        async def turn(interaction: discord.Interaction) -> None:
            self.page += step
            self.confirm = None
            await self._redraw(interaction)

        return turn

    async def _on_fitting(self, interaction: discord.Interaction) -> None:
        await self.open_fitting(interaction, None)

    async def _on_mine(self, interaction: discord.Interaction) -> None:
        names = [
            f"• {item.name}" + (f" ×{self.owned[item.key]}" if item.kind == "consumable" else "")
            for item in catalog.ITEMS
            if self.owned.get(item.key)
        ]
        text = "\n".join(names) if names else "Tu n'as encore rien acheté."
        await interaction.response.send_message(f"🎒 **Mes objets**\n{text}", ephemeral=True)

    def _item_callback(self, item: Item):
        async def clicked(interaction: discord.Interaction) -> None:
            if item.category in fitting.VISUAL_CATEGORIES:
                await self.open_fitting(interaction, item.key)
                return
            if self.confirm != item.key:  # one more click to confirm a purchase without preview
                self.confirm = item.key
                await self._redraw(interaction)
                return
            self.confirm = None
            await interaction.response.defer()
            result = await self.buy(interaction, item)
            if result.ok:
                self.owned = _owned_after(self.owned, [item.key])
                self.balance = result.balance
                self.notice = f"✅ {item.name} acheté."
            else:
                self.notice = "❌ " + REFUSALS.get(result.reason, "Achat impossible.")
            await self._redraw(interaction)

        return clicked

"""The private card carousel: ◀ ▶ to move, 📤 to post the current card in the channel."""

from __future__ import annotations

import io
from collections.abc import Awaitable, Callable

import discord
from loguru import logger

FILENAME = "wrapped.png"
TIMEOUT = 14 * 60  # an interaction token dies at 15 minutes

Render = Callable[[str, int, int], Awaitable[bytes]]
Share = Callable[[discord.Interaction, bytes], Awaitable[None]]


def as_file(data: bytes, filename: str = FILENAME) -> discord.File:
    return discord.File(io.BytesIO(data), filename=filename)


class WrappedView(discord.ui.View):
    def __init__(self, owner_id: int, keys: list[str], render: Render, on_share: Share | None) -> None:
        super().__init__(timeout=TIMEOUT)
        self.owner_id, self.keys, self.render, self.on_share = owner_id, keys, render, on_share
        self.index = 0
        self._cache: dict[int, bytes] = {}  # rendering is deterministic: a card is drawn once per carousel
        if on_share is None:
            self.remove_item(self.share)
        self._sync()

    async def current(self) -> bytes:
        if self.index not in self._cache:
            self._cache[self.index] = await self.render(self.keys[self.index], self.index + 1, len(self.keys))
        return self._cache[self.index]

    def _sync(self) -> None:
        self.previous.disabled = self.index == 0
        self.next.disabled = self.index >= len(self.keys) - 1

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.owner_id

    async def _move(self, interaction: discord.Interaction, step: int) -> None:
        await interaction.response.defer()
        self.index = max(0, min(len(self.keys) - 1, self.index + step))
        self._sync()
        data = await self.current()
        await interaction.edit_original_response(attachments=[as_file(data)], view=self)

    @discord.ui.button(emoji="◀️", style=discord.ButtonStyle.secondary)
    async def previous(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._move(interaction, -1)

    @discord.ui.button(emoji="▶️", style=discord.ButtonStyle.primary)
    async def next(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._move(interaction, 1)

    @discord.ui.button(label="Partager", emoji="📤", style=discord.ButtonStyle.success)
    async def share(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.defer(ephemeral=True, thinking=False)
        if self.on_share:
            await self.on_share(interaction, await self.current())

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        # `tree.on_error` never sees views: without this a failure stays on « is thinking… ».
        logger.opt(exception=error).error("Wrapped button failed")
        try:
            await interaction.followup.send("Quelque chose a échoué, relance `/wrapped`.", ephemeral=True)
        except (discord.HTTPException, discord.ClientException):
            logger.warning("Wrapped: could not report a button failure")

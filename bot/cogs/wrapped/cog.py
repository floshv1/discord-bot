"""Wrapped 2026: each member's year as swipeable cards, and a server recap at release time."""

from __future__ import annotations

import asyncio
import datetime as dt
import time

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks
from loguru import logger

from bot.cogs.announce import service as announce_service
from bot.cogs.wrapped import cards, rules, service
from bot.cogs.wrapped.views import WrappedView, as_file

SHARE_COOLDOWN = 120.0
AVATAR_TIMEOUT = 5.0
RETRY_AFTER = 600.0  # a failed release is tried again this much later, not every minute
RECAP_TEXT = "🎉 **Le Wrapped {year} est sorti !** Lance `/wrapped` pour découvrir ton année sur le serveur."

__all__ = ["WrappedCog", "WrappedView"]


def now() -> dt.datetime:
    return discord.utils.utcnow()


class WrappedCog(commands.Cog):
    admin = app_commands.Group(
        name="wrapped-admin",
        description="Wrapped : aperçu, recalcul et récap.",
        guild_only=True,
        default_permissions=discord.Permissions(manage_guild=True),
    )

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._shared: dict[int, float] = {}
        self._lock = asyncio.Lock()
        self._next_try = 0.0

    async def cog_load(self) -> None:
        self.release_ticker.start()

    async def cog_unload(self) -> None:
        self.release_ticker.cancel()

    # --- sharing -------------------------------------------------------------

    def share_wait(self, user_id: int, *, at: float) -> float:
        last = self._shared.get(user_id)
        return 0 if last is None or at - last >= SHARE_COOLDOWN else SHARE_COOLDOWN - (at - last)

    def mark_shared(self, user_id: int, *, at: float) -> None:
        self._shared[user_id] = at

    async def _share(self, interaction: discord.Interaction, data: bytes) -> None:
        wait = self.share_wait(interaction.user.id, at=time.monotonic())
        if wait:
            await interaction.followup.send(f"Attends encore {int(wait) + 1} s avant de repartager.", ephemeral=True)
            return
        channel = interaction.channel
        if not isinstance(channel, discord.abc.Messageable):
            await interaction.followup.send("Je ne peux pas partager ici.", ephemeral=True)
            return
        try:
            await channel.send(
                f"{interaction.user.mention} partage son Wrapped {rules.YEAR} ✨",
                file=as_file(data),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            await interaction.followup.send("Je n'ai pas le droit d'écrire dans ce salon.", ephemeral=True)
            return
        self.mark_shared(interaction.user.id, at=time.monotonic())
        await interaction.followup.send("Partagé ! 🎉", ephemeral=True)

    # --- rendering -----------------------------------------------------------

    async def _avatar(self, member: discord.abc.User) -> bytes | None:
        try:
            asset = member.display_avatar.replace(size=256, format="png")
            return await asyncio.wait_for(asset.read(), AVATAR_TIMEOUT)
        except (discord.HTTPException, aiohttp.ClientError, TimeoutError, ValueError):
            return None

    async def _context(self, guild: discord.Guild, member: discord.abc.User, ids: set[int]) -> cards.CardContext:
        names = {}
        for uid in ids:
            m = guild.get_member(uid)
            if m:
                names[uid] = m.display_name
        channels = {c.id: c.name for c in guild.channels}
        return cards.CardContext(
            name=member.display_name,
            avatar=await self._avatar(member),
            guild_name=guild.name,
            names=names,
            channels=channels,
        )

    async def _show(
        self, interaction: discord.Interaction, member: discord.abc.User, stats: dict, *, shareable: bool
    ) -> None:
        guild = interaction.guild
        assert guild is not None
        ctx = await self._context(guild, member, {stats.get("buddy_id") or 0})
        keys = cards.plan_cards(stats)

        async def render(key: str, index: int, total: int) -> bytes:
            return await asyncio.to_thread(cards.render_card, key, stats, ctx, index, total)

        view = WrappedView(interaction.user.id, keys, render, self._share if shareable else None)
        await interaction.followup.send(file=as_file(await view.current()), view=view, ephemeral=True)

    # --- /wrapped ------------------------------------------------------------

    @app_commands.command(name="wrapped", description=f"Ton année {rules.YEAR} sur le serveur.")
    @app_commands.guild_only()
    async def wrapped(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        state = rules.availability(now())
        if state == "before":
            when = rules.RELEASE_AT.strftime("%d/%m à %H h")
            await interaction.followup.send(f"Le Wrapped {rules.YEAR} arrive le {when}. Patience ! 🎁", ephemeral=True)
            return
        if state == "closed":
            await interaction.followup.send(
                f"Le Wrapped {rules.YEAR} est terminé. Rendez-vous l'an prochain !", ephemeral=True
            )
            return
        run = await service.get_run(interaction.guild_id, rules.YEAR)
        if run is None:
            await interaction.followup.send(
                "Le Wrapped est en préparation, réessaie dans quelques minutes.", ephemeral=True
            )
            return
        stats = await service.load_stats(interaction.guild_id, rules.YEAR, interaction.user.id)
        if stats is None:
            await interaction.followup.send(
                "Tu n'as pas de Wrapped cette année : pas assez d'activité, ou tu es arrivé après le bilan. "
                "Rendez-vous l'an prochain !",
                ephemeral=True,
            )
            return
        await self._show(interaction, interaction.user, stats, shareable=True)

    # --- admin -----------------------------------------------------------------

    @admin.command(name="apercu", description="Voir les cartes d'un membre, calculées maintenant.")
    @app_commands.describe(membre="Le membre (toi par défaut)")
    async def preview(self, interaction: discord.Interaction, membre: discord.Member | None = None) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        assert guild is not None
        target = membre or interaction.user
        end = min(now(), rules.RELEASE_AT)
        stats, _ = await service.compute_all(guild.id, rules.PERIOD_START, end, self._members(guild))
        if target.id not in stats:
            await interaction.followup.send(f"{target.display_name} n'a aucune donnée cette année.", ephemeral=True)
            return
        await self._show(interaction, target, stats[target.id], shareable=False)

    @admin.command(name="recalculer", description="Refaire l'instantané (même date de fin).")
    async def recompute(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        assert guild is not None
        run = await service.get_run(guild.id, rules.YEAR)
        if run is None:
            await interaction.followup.send("Le Wrapped n'est pas encore sorti.", ephemeral=True)
            return
        count = await self._snapshot(guild, run["period_end"])
        await interaction.followup.send(f"Instantané refait : {count} membres.", ephemeral=True)

    @admin.command(name="publier-recap", description="(Re)publier le récap du serveur.")
    async def publish_recap(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        assert guild is not None
        ok = await self.post_recap(guild)
        text = "Récap publié." if ok else "Impossible : Wrapped pas encore sorti ou salon d'annonces non configuré."
        await interaction.followup.send(text, ephemeral=True)

    # --- release ---------------------------------------------------------------

    @staticmethod
    def _members(guild: discord.Guild) -> set[int]:
        return {m.id for m in guild.members if not m.bot}

    async def _snapshot(self, guild: discord.Guild, period_end: dt.datetime) -> int:
        stats, summary = await service.compute_all(guild.id, rules.PERIOD_START, period_end, self._members(guild))
        await service.save_snapshot(guild.id, rules.YEAR, period_end, stats, summary)
        logger.info(f"Wrapped: snapshot saved for {len(stats)} members (until {period_end:%Y-%m-%d %H:%M}).")
        return len(stats)

    async def release(self, guild: discord.Guild) -> None:
        await self._snapshot(guild, rules.RELEASE_AT)
        if not await self.post_recap(guild):
            # The ticker retries every RETRY_AFTER until the recap exists.
            logger.warning("Wrapped: no announce channel, recap not posted yet (/wrapped-admin publier-recap).")

    async def post_recap(self, guild: discord.Guild) -> bool:
        run = await service.get_run(guild.id, rules.YEAR)
        channel_id = await announce_service.get_announce_channel(guild.id)
        channel = guild.get_channel(channel_id) if channel_id else None
        if run is None or not isinstance(channel, discord.TextChannel):
            return False
        summary = service.summary_of(run)
        ids = {
            uid
            for group in ("podiums", "top_people")
            for people in (summary.get(group) or {}).values()
            for uid, _ in people
        }
        ctx = await self._context(guild, guild.me, ids)
        images = await asyncio.to_thread(self._recap_images, summary, ctx)
        text = RECAP_TEXT.format(year=rules.YEAR)
        if run["recap_message_id"] and run["recap_channel_id"] == channel.id:
            try:
                message = await channel.fetch_message(run["recap_message_id"])
                await message.edit(content=text, attachments=self._files(images))
                return True
            except discord.NotFound:
                pass
        message = await channel.send(text, files=self._files(images), allowed_mentions=discord.AllowedMentions.none())
        await service.set_recap(guild.id, rules.YEAR, channel.id, message.id)
        return True

    @staticmethod
    def _recap_images(summary: dict, ctx: cards.CardContext) -> list[tuple[str, bytes]]:
        """The overview, then the months and the top 10 when the snapshot has them."""
        images = [("wrapped-serveur.png", cards.render_server(summary, ctx))]
        for name, render in (
            ("wrapped-mois.png", cards.render_server_months),
            ("wrapped-top10.png", cards.render_server_people),
        ):
            data = render(summary, ctx)
            if data:
                images.append((name, data))
        return images

    @staticmethod
    def _files(images: list[tuple[str, bytes]]) -> list[discord.File]:
        return [as_file(data, name) for name, data in images]

    @tasks.loop(minutes=1)
    async def release_ticker(self) -> None:
        if rules.availability(now()) != "open" or self._lock.locked() or time.monotonic() < self._next_try:
            return
        guild_id = self.bot.config.guild_id  # type: ignore[attr-defined]
        async with self._lock:
            try:
                run = await service.get_run(guild_id, rules.YEAR)
                if run is not None and run["recap_message_id"]:
                    return
                guild = self.bot.get_guild(guild_id)
                if guild is None:
                    return
                if run is None:
                    logger.info("Wrapped: release time, computing the snapshot.")
                    await self.release(guild)
                elif not await self.post_recap(guild):
                    # Snapshot saved but no recap yet (no channel, or Discord failed): try again later.
                    self._next_try = time.monotonic() + RETRY_AFTER
            except Exception:
                self._next_try = time.monotonic() + RETRY_AFTER
                logger.exception("Wrapped: release failed, retrying later")

    @release_ticker.before_loop
    async def _before(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(WrappedCog(bot))

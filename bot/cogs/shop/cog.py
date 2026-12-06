"""/boutique, the fitting room and /profil-modifier.

The fitting room renders the member's real /profil card (`ProfileCog.build`) with the trial style.
Buying goes through `service.checkout`, with the colour role as its delivery: a role Discord refuses
rolls the purchase back.
"""

from __future__ import annotations

import asyncio
import dataclasses
import io
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands, tasks
from loguru import logger

from bot.cogs.currency import service as currency_service
from bot.cogs.levels import schedule
from bot.cogs.levels import service as levels_service
from bot.cogs.levels.cog import LevelsCog
from bot.cogs.loldle import collection as loldle_collection
from bot.cogs.profile.card import render_profile
from bot.cogs.shop import catalog, fitting, roles, service, showcase
from bot.cogs.shop.announce import announce
from bot.cogs.shop.catalog import Item
from bot.cogs.shop.fitting import FittingState
from bot.cogs.shop.service import CheckoutResult
from bot.cogs.shop.style import ProfileStyle, resolve
from bot.cogs.shop.views import FittingRoomView, ShopView
from bot.db.client import get_pool

CLOSED = "La boutique ouvre avec la grande mise à jour."
ADMIN = discord.Permissions(administrator=True)
RENDER_EVERY = 3.0


class ShopCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.limiter = fitting.RenderLimiter(RENDER_EVERY)
        self._shown_edition: dict[int, str | None] = {}  # guild → edition drawn on the window

    async def cog_load(self) -> None:
        self.bot.add_view(showcase.ShowcaseView())
        self.ticker.start()

    async def cog_unload(self) -> None:
        self.ticker.cancel()

    @tasks.loop(hours=1)
    async def ticker(self) -> None:
        try:
            await self.hourly(self.bot.config.guild_id)  # type: ignore[attr-defined]
        except Exception:
            logger.exception("Shop: hourly tick failed")

    @ticker.before_loop
    async def before_ticker(self) -> None:
        await self.bot.wait_until_ready()

    async def hourly(self, guild_id: int) -> None:
        """Open/close limited editions: announce once, redraw the window when the edition changes."""
        if await levels_service.active_season(guild_id) is None:
            return
        edition = catalog.open_edition(catalog.paris_today())
        if edition is not None:
            new = await get_pool().fetchval(
                "INSERT INTO shop_editions_announced (guild_id, edition) VALUES ($1, $2)"
                " ON CONFLICT DO NOTHING RETURNING edition",
                guild_id,
                edition.key,
            )
            if new is not None:
                await announce(
                    self.bot,
                    guild_id,
                    f"⏳ **Édition limitée : {edition.name}** — cadre, fond et titre en vente jusqu'au "
                    f"{edition.end:%d/%m}, dans `/boutique`. Ils ne reviendront jamais.",
                )
        key = edition.key if edition else None
        if guild_id not in self._shown_edition or self._shown_edition[guild_id] != key:
            await self.refresh_showcase(guild_id)
            self._shown_edition[guild_id] = key

    async def refresh_showcase(self, guild_id: int) -> None:
        """Post or edit the shop window (/setup boutique salon). Closed until the season opens."""
        row = await get_pool().fetchrow(
            "SELECT showcase_channel_id, showcase_message_id FROM shop_config WHERE guild_id = $1", guild_id
        )
        if not row or not row["showcase_channel_id"]:
            return
        guild = self.bot.get_guild(guild_id)
        channel = guild.get_channel(row["showcase_channel_id"]) if guild else None
        if channel is None:
            return
        launched = await levels_service.active_season(guild_id) is not None
        file = None
        if launched:
            png = await asyncio.to_thread(showcase.render_showcase, catalog.open_edition(catalog.paris_today()))
            file = discord.File(io.BytesIO(png), filename=showcase.FILENAME)
        when = None if launched else await schedule.get_launch(guild_id)
        message_id = await showcase.publish(
            channel,
            row["showcase_message_id"],
            embed=showcase.window_embed(launched, when),
            file=file,
            view=showcase.ShowcaseView(),
        )
        if message_id != row["showcase_message_id"]:
            await get_pool().execute(
                "UPDATE shop_config SET showcase_message_id = $2 WHERE guild_id = $1", guild_id, message_id
            )

    # --- the member's card, dressed --------------------------------------------------------------

    async def render_card(
        self, guild: discord.Guild, member: Any, style: ProfileStyle, *, preview: bool, badges: list[str] | None = None
    ) -> bytes:
        """`preview`: the fitting room, where a colour not worn yet still shows on the name."""
        profile = self.bot.cogs.get("ProfileCog")
        season = await levels_service.active_season(guild.id)
        data = await profile.build(guild, member, season)  # type: ignore[union-attr]
        resolved = resolve(style)
        if not preview:
            resolved = dataclasses.replace(resolved, name_color=None)  # the real colour is the Discord role
        splash = await self.splash(resolved.splash_champion) if resolved.splash_champion else None
        avatar = await LevelsCog._avatar(member)
        labels = badges if badges is not None else await self.badge_labels(guild.id, style)
        return await asyncio.to_thread(render_profile, data, avatar, resolved, splash, labels)

    async def splash(self, champion_id: str) -> bytes | None:
        """A splash background, from the LoLdle cache; None (plain gradient) without the LoLdle cog."""
        loldle = self.bot.cogs.get("LoldleCog")
        session = getattr(loldle, "_session", None)
        if session is None:
            return None
        return await loldle_collection.splash(champion_id, session)

    async def badge_options(self, guild_id: int, user_id: int) -> list[tuple[str, str]]:
        achievements = self.bot.cogs.get("AchievementsCog")
        if achievements is None:
            return []
        return await achievements.badge_options(guild_id, user_id)  # type: ignore[attr-defined]

    async def badge_labels(self, guild_id: int, style: ProfileStyle) -> list[str]:
        """Names of the equipped badges; the achievements cog provides them when loaded."""
        achievements = self.bot.cogs.get("AchievementsCog")
        if achievements is None or not style.badges:
            return []
        return await achievements.badge_labels(guild_id, list(style.badges))  # type: ignore[attr-defined]

    # --- fitting-room actions ------------------------------------------------------------------

    def actions(self, guild: discord.Guild, member: discord.Member) -> Any:
        cog = self

        class Actions:
            async def render(self, style: ProfileStyle) -> bytes:
                return await cog.render_card(guild, member, style, preview=True)

            async def buy(self, keys: list[str], trial: ProfileStyle) -> CheckoutResult:
                deliver = None
                if trial.color and any(k.startswith("color") for k in keys):
                    deliver = roles.color_delivery(member, trial.color, await roles.get_role_ids(guild.id))
                return await service.checkout(guild.id, member.id, keys, deliver=deliver)

            async def apply(self, style: ProfileStyle) -> None:
                before = await service.get_style(guild.id, member.id)
                if set(style.badges) - set(before.badges):  # new badges must be earned ones
                    allowed = {value for _, value in await cog.badge_options(guild.id, member.id)}
                    if not set(style.badges) <= allowed:
                        raise ValueError("badge non débloqué")
                await service.set_style(guild.id, member.id, style)
                if style.color != before.color:
                    try:
                        await roles.apply_color(member, style.color, await roles.get_role_ids(guild.id))
                    except roles.ColorRoleError as exc:
                        logger.warning(f"Shop: colour role for {member.id} failed: {exc}")
                        raise ValueError(
                            "couleur enregistrée, mais Discord refuse le rôle : préviens un admin"
                        ) from exc

            async def gift(self, recipient_id: int, trial: ProfileStyle) -> CheckoutResult:
                recipient = guild.get_member(recipient_id)
                if recipient is None or recipient.bot:
                    return CheckoutResult(False, "invalid")
                keys = fitting.gift_keys(trial, await service.owned(guild.id, recipient_id))
                if not keys:
                    return CheckoutResult(False, "owned")
                result = await service.checkout(guild.id, member.id, keys, recipient_id=recipient_id)
                if result.ok:
                    await cog.notify_gift(member, recipient, keys)
                return result

        return Actions()

    async def notify_gift(self, giver: Any, recipient: Any, keys: list[str]) -> None:
        names = ", ".join(service.catalog.BY_KEY[k].name for k in keys)
        try:
            await recipient.send(f"🎁 {giver.display_name} t'a offert : {names}. Équipe-les avec `/profil-modifier`.")
        except discord.HTTPException:
            pass  # DMs closed: the gift is in the inventory anyway

    async def open_fitting(
        self, interaction: discord.Interaction, preselect: str | None, *, owned_only: bool = False
    ) -> None:
        guild, member = interaction.guild, interaction.user
        assert guild is not None
        trial = await service.get_style(guild.id, member.id)
        if preselect:
            slot = {"bg": "background", "frame": "frame", "title": "title", "color": "color"}.get(
                preselect.split(":")[0]
            )
            slot = slot or ("color" if preselect.startswith("color_premium") else "accent")
            value = "accent:" + next(iter(fitting.catalog.ACCENTS)) if preselect == "accent" else preselect
            trial = fitting.with_slot(trial, slot, value)
        owned = await service.owned(guild.id, member.id)
        state = FittingState(
            trial=trial,
            owned=owned,
            collection=await service.collection(guild.id, member.id),
            balance=await currency_service.get_balance(guild.id, member.id),
            badge_options=await self.badge_options(guild.id, member.id) if owned_only else [],
            badge_slots=service.badge_slots(owned),
        )
        view = FittingRoomView(
            owner_id=member.id, state=state, actions=self.actions(guild, member), owned_only=owned_only,
            limiter=self.limiter,
        )  # fmt: skip
        await interaction.response.send_message(view=view, ephemeral=True)

    # --- commands ------------------------------------------------------------------------------

    @app_commands.command(name="boutique", description="La boutique : couleurs, titres, cadres, fonds et objets.")
    @app_commands.guild_only()
    async def shop(self, interaction: discord.Interaction) -> None:
        if await levels_service.active_season(interaction.guild_id) is None:
            await interaction.response.send_message(CLOSED, ephemeral=True)
            return
        guild, member = interaction.guild, interaction.user

        async def buy(i: discord.Interaction, item: Item) -> CheckoutResult:
            return await service.checkout(guild.id, member.id, [item.key])

        view = ShopView(
            owner_id=member.id,
            owned=await service.owned(guild.id, member.id),
            balance=await currency_service.get_balance(guild.id, member.id),
            open_fitting=self.open_fitting,
            buy=buy,
        )
        await interaction.response.send_message(view=view, ephemeral=True)

    @app_commands.command(name="profil-modifier", description="Changer ton fond, ton cadre, ton titre et ta couleur.")
    @app_commands.guild_only()
    async def edit_profile(self, interaction: discord.Interaction) -> None:
        if await levels_service.active_season(interaction.guild_id) is None:
            await interaction.response.send_message(CLOSED, ephemeral=True)
            return
        await self.open_fitting(interaction, None, owned_only=True)

    @app_commands.command(name="donner", description="Donner des floshcoins à un membre (5 % de taxe pour la banque).")
    @app_commands.describe(membre="À qui donner", montant=f"Au moins {service.GIFT_MIN} pièces")
    @app_commands.guild_only()
    async def give(self, interaction: discord.Interaction, membre: discord.Member, montant: int) -> None:
        if await levels_service.active_season(interaction.guild_id) is None:
            await interaction.response.send_message(CLOSED, ephemeral=True)
            return
        if membre.bot:
            await interaction.response.send_message("On ne donne pas de pièces aux bots.", ephemeral=True)
            return
        result = await service.give(interaction.guild_id, interaction.user.id, membre.id, montant)
        if not result.ok:
            reasons = {
                "minimum": f"Le don minimum est de {fitting.coins(service.GIFT_MIN)}.",
                "cap": f"Tu peux encore donner {fitting.coins(result.left_today)} aujourd'hui "
                f"(au plus {fitting.coins(service.GIFT_DAILY_MAX)} par jour).",
                "funds": f"Il te faut {fitting.coins(montant + result.tax)} (taxe comprise), "
                f"tu as {fitting.coins(result.balance)}.",
                "invalid": "Tu ne peux pas te donner des pièces à toi-même.",
                "closed": CLOSED,
            }
            await interaction.response.send_message(reasons[result.reason], ephemeral=True)
            return
        await interaction.response.send_message(
            f"{interaction.user.mention} a donné **{fitting.coins(montant)}** à {membre.mention} "
            f"(taxe {fitting.coins(result.tax)}).",
            allowed_mentions=discord.AllowedMentions.none(),
        )

    # --- /boutique-admin ------------------------------------------------------------------------

    admin = app_commands.Group(
        name="boutique-admin",
        description="Inventaires de la boutique (admins).",
        default_permissions=ADMIN,
        guild_only=True,
    )

    async def item_autocomplete(self, interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        text = current.lower()
        return [
            app_commands.Choice(name=f"{item.name} ({item.key})"[:100], value=item.key)
            for item in service.catalog.ITEMS
            if text in item.key.lower() or text in item.name.lower()
        ][:25]

    async def _admin_reply(self, interaction: discord.Interaction, text: str) -> None:
        await interaction.response.send_message(text, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    async def _uncolour(self, interaction: discord.Interaction, member: Any, key: str) -> None:
        """A colour taken back also leaves the member's name."""
        target = interaction.guild.get_member(member.id) if interaction.guild else None
        if key.startswith("color") and target is not None:
            try:
                await roles.apply_color(target, None, await roles.get_role_ids(interaction.guild_id))
            except roles.ColorRoleError as exc:
                logger.warning(f"Shop admin: could not remove the colour role of {member.id}: {exc}")

    @admin.command(name="inventaire", description="Les objets d'un membre.")
    async def admin_inventory(self, interaction: discord.Interaction, membre: discord.Member) -> None:
        owned = await service.owned(interaction.guild_id, membre.id)
        lines = [
            f"• {item.name} (`{item.key}`)" + (f" ×{owned[item.key]}" if item.kind == "consumable" else "")
            for item in service.catalog.ITEMS
            if owned.get(item.key)
        ]
        body = "\n".join(lines) or "Aucun objet."
        await self._admin_reply(interaction, f"🎒 {membre.mention}\n{body}")

    @admin.command(name="donner-objet", description="Donner un objet sans le faire payer.")
    @app_commands.autocomplete(objet=item_autocomplete)
    async def admin_grant(self, interaction: discord.Interaction, membre: discord.Member, objet: str) -> None:
        ok = await service.admin_grant(interaction.guild_id, membre.id, objet)
        logger.info(f"Shop admin: {interaction.user.id} grant {objet} to {membre.id}: {ok}")
        refused = "❌ Objet inconnu, déjà possédé ou réserve pleine."
        await self._admin_reply(interaction, f"✅ `{objet}` donné à {membre.mention}." if ok else refused)

    @admin.command(name="retirer-objet", description="Reprendre un objet sans rembourser.")
    @app_commands.autocomplete(objet=item_autocomplete)
    async def admin_remove(self, interaction: discord.Interaction, membre: discord.Member, objet: str) -> None:
        ok = await service.admin_remove(interaction.guild_id, membre.id, objet)
        logger.info(f"Shop admin: {interaction.user.id} remove {objet} from {membre.id}: {ok}")
        if ok:
            await self._uncolour(interaction, membre, objet)
        refused = "❌ Il n'a pas cet objet."
        await self._admin_reply(interaction, f"✅ `{objet}` retiré à {membre.mention}." if ok else refused)

    @admin.command(name="rembourser", description="Reprendre un objet et lui rendre son prix.")
    @app_commands.autocomplete(objet=item_autocomplete)
    async def admin_refund(self, interaction: discord.Interaction, membre: discord.Member, objet: str) -> None:
        amount = await service.refund(interaction.guild_id, membre.id, objet)
        logger.info(f"Shop admin: {interaction.user.id} refund {objet} to {membre.id}: {amount}")
        if amount is None:
            await self._admin_reply(interaction, "❌ Il n'a pas cet objet.")
            return
        await self._uncolour(interaction, membre, objet)
        await self._admin_reply(interaction, f"✅ `{objet}` repris, {fitting.coins(amount)} rendus à {membre.mention}.")


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ShopCog(bot))

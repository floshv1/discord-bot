"""/boutique, the fitting room and /profil-modifier.

The fitting room renders the member's real /profil card (`ProfileCog.build`) with the trial style.
Buying goes through `service.checkout`, with the colour role as its delivery: a role Discord refuses
rolls the purchase back.
"""

from __future__ import annotations

import asyncio
import dataclasses
import io
from types import SimpleNamespace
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
from bot.cogs.shop import catalog, fitting, requests, requests_ui, roles, service, showcase
from bot.cogs.shop.announce import announce
from bot.cogs.shop.catalog import Item
from bot.cogs.shop.fitting import FittingState
from bot.cogs.shop.service import CheckoutResult
from bot.cogs.shop.style import ProfileStyle, resolve
from bot.cogs.shop.views import DRAWING, FittingRoomView, ShopView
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
        self.bot.add_dynamic_items(requests_ui.RequestButton)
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
        """Refund requests left unanswered, then open/close limited editions: announce once, redraw the
        window when the edition changes."""
        try:
            await self.expire_requests(guild_id)  # even between seasons: a paid request is always settled
        except Exception:
            logger.exception("Shop: request expiry failed")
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
        state.notice = DRAWING
        view._build()
        await interaction.response.send_message(view=view, ephemeral=True)
        await view.draw(interaction)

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

        async def reload() -> tuple[dict[str, int], int]:
            return await service.owned(guild.id, member.id), await currency_service.get_balance(guild.id, member.id)

        staff = await self.shop_channel(guild.id, "staff_channel_id")
        owned, balance = await reload()
        view = ShopView(
            owner_id=member.id,
            owned=owned,
            balance=balance,
            reload=reload,
            open_fitting=self.open_fitting,
            buy=buy,
            ask=self.ask if staff is not None else None,
        )
        await interaction.response.send_message(view=view, ephemeral=True)

    # --- requests checked by a moderator (lot 3b) ----------------------------------------------

    async def shop_channel(self, guild_id: int, column: str) -> Any:
        """The staff or #vitrine channel set by /setup boutique, or None."""
        assert column in ("staff_channel_id", "vitrine_channel_id")
        channel_id = await get_pool().fetchval(f"SELECT {column} FROM shop_config WHERE guild_id = $1", guild_id)
        guild = self.bot.get_guild(guild_id)
        return guild.get_channel(channel_id) if guild and channel_id else None

    async def ask(self, interaction: discord.Interaction, kind: str) -> None:
        async def on_fields(i: discord.Interaction, fields: dict[str, str]) -> None:
            await self.submit_request(i, kind, fields)  # type: ignore[arg-type]

        await interaction.response.send_modal(requests_ui.RequestModal(kind, on_fields))  # type: ignore[arg-type]

    async def submit_request(
        self, interaction: discord.Interaction, kind: requests.Kind, fields: dict[str, str]
    ) -> None:
        """Check the form, take the price, post the card in the staff channel."""
        guild_id, member = interaction.guild_id, interaction.user
        assert guild_id is not None

        # The debit, the staff card and the bookkeeping can outlast Discord's 3 s: answer later.
        await interaction.response.defer(ephemeral=True, thinking=True)

        async def reply(text: str) -> None:
            await interaction.followup.send(text, ephemeral=True, allowed_mentions=requests_ui.NO_MENTIONS)

        try:
            content = requests.clean(kind, fields)
        except requests.RequestError as err:
            await reply("❌ " + requests_ui.REFUSALS[err.reason])
            return
        staff = await self.shop_channel(guild_id, "staff_channel_id")
        if staff is None:
            await reply("❌ " + requests_ui.REFUSALS["unavailable"])
            return
        outcome = await requests.submit(guild_id, member.id, kind, content)
        if not outcome.ok or outcome.request is None:
            await reply("❌ " + requests_ui.REFUSALS.get(outcome.reason, "Demande impossible."))
            return
        request = outcome.request
        try:
            message = await staff.send(
                embed=requests_ui.staff_embed(request, member.display_name),
                view=requests_ui.staff_view(request.id),
                allowed_mentions=requests_ui.NO_MENTIONS,
            )
        except discord.HTTPException as exc:
            logger.warning(f"Shop requests: staff channel unreachable for request {request.id}: {exc}")
            await requests.refuse(request.id, self.bot.user.id, "salon staff injoignable")  # type: ignore[union-attr]
            await reply("❌ Les modos sont injoignables pour l'instant : tu as été remboursé.")
            return
        await requests.set_staff_message(request.id, staff.id, message.id)
        await reply(
            f"✅ Demande envoyée aux modos : {fitting.coins(request.amount)} réservés. Réponse sous 48 h, "
            "sinon tu es remboursé."
        )

    async def accept_request(self, interaction: discord.Interaction, request_id: int) -> None:
        """A moderator's ✅: deliver, close the card, tell the member. A failed delivery changes nothing."""
        if await levels_service.active_season(interaction.guild_id) is None:
            await interaction.response.send_message(CLOSED, ephemeral=True)
            return
        refusal = await self.may_decide(interaction, request_id)
        if refusal:
            await interaction.response.send_message(refusal, ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        assert guild is not None
        outcome = await requests.accept(request_id, interaction.user.id, self._delivery(guild))
        request = outcome.request
        if not outcome.ok or request is None:
            if outcome.reason == "delivery":
                text = f"❌ Livraison impossible : {outcome.detail}. La demande reste en attente."
            else:
                text = "Cette demande a déjà été traitée."
            await interaction.followup.send(text, ephemeral=True, allowed_mentions=requests_ui.NO_MENTIONS)
            return
        moderator = getattr(interaction.user, "display_name", "un modo")
        await self.close_card(request, "accepted", f"✅ Acceptée par {moderator}")
        spec = requests_ui.KINDS[request.kind]
        done = {
            "title": f"Ton titre « {request.content.get('texte', '')} » est à toi : porte-le avec `/profil-modifier`.",
            "role": f"Ton rôle « {request.content.get('nom', '')} » est en place.",
            "feature": "Ta mise en avant est publiée dans #vitrine.",
        }[request.kind]
        await self.tell(guild, request.user_id, f"✅ Demande acceptée ({spec.name}). {done}")
        await interaction.followup.send("✅ Demande acceptée et livrée.", ephemeral=True)

    def _delivery(self, guild: discord.Guild) -> requests.Deliver:
        async def deliver(conn: Any, request: requests.Request) -> None:
            content = request.content
            if request.kind == "title":
                await requests.store_title(conn, guild.id, request.user_id, content["texte"])
                return
            if request.kind == "role":
                member = guild.get_member(request.user_id)
                if member is None:
                    raise RuntimeError("le membre a quitté le serveur (refuse-la pour le rembourser)")
                existing = await requests.custom_role_id(guild.id, request.user_id)
                try:
                    role_id = await roles.custom_role(guild, member, content["nom"], content["couleur"], existing)
                except discord.HTTPException as exc:
                    raise RuntimeError(
                        f"Discord refuse le rôle ({exc.text or exc.status}) : le bot a-t-il « Gérer les rôles » "
                        "et un rôle placé assez haut ?"
                    ) from exc
                await requests.set_custom_role(conn, guild.id, request.user_id, role_id)
                return
            vitrine = await self.shop_channel(guild.id, "vitrine_channel_id")
            if vitrine is None:
                raise RuntimeError("aucun salon #vitrine configuré (`/setup boutique vitrine:`)")
            member = guild.get_member(request.user_id) or SimpleNamespace(display_name="Un membre")
            try:
                post = await vitrine.send(
                    embed=requests_ui.vitrine_embed(request, member), allowed_mentions=requests_ui.NO_MENTIONS
                )
            except discord.HTTPException as exc:
                raise RuntimeError(f"#vitrine refuse la publication ({exc.text or exc.status})") from exc
            try:
                await post.create_thread(name=content["titre"][:100])
            except discord.HTTPException as exc:
                logger.warning(f"Shop requests: no thread under featured post {request.id}: {exc}")

        return deliver

    async def may_decide(self, interaction: discord.Interaction, request_id: int) -> str | None:
        """Why this member may not decide on the request, or None. A moderator never judges their own."""
        perms = interaction.permissions
        if not (perms.manage_roles or perms.moderate_members or perms.administrator):
            return "Seuls les modos peuvent traiter les demandes."
        request = await requests.get(request_id)
        if request is not None and request.user_id == interaction.user.id:
            return "Tu ne peux pas traiter ta propre demande : un autre modo s'en charge."
        return None

    async def refuse_request(self, interaction: discord.Interaction, request_id: int, reason: str) -> None:
        refusal = await self.may_decide(interaction, request_id)
        if refusal:
            await interaction.response.send_message(refusal, ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        outcome = await requests.refuse(request_id, interaction.user.id, reason)
        request = outcome.request
        if not outcome.ok or request is None:
            await interaction.followup.send("Cette demande a déjà été traitée.", ephemeral=True)
            return
        moderator = getattr(interaction.user, "display_name", "un modo")
        await self.close_card(request, "refused", f"❌ Refusée par {moderator} : {reason}")
        spec = requests_ui.KINDS[request.kind]
        await self.tell(
            interaction.guild,
            request.user_id,
            f"❌ Ta demande ({spec.name}) a été refusée : {reason}\n{fitting.coins(request.amount)} t'ont été rendus.",
        )
        await interaction.followup.send("Demande refusée, membre remboursé.", ephemeral=True)

    async def expire_requests(self, guild_id: int) -> None:
        guild = self.bot.get_guild(guild_id)
        for request in await requests.expire_due(guild_id):
            await self.close_card(request, "expired", "⌛ Sans réponse sous 48 h : remboursée.")
            spec = requests_ui.KINDS[request.kind]
            await self.tell(
                guild,
                request.user_id,
                f"⌛ Ta demande ({spec.name}) n'a pas eu de réponse sous 48 h : "
                f"{fitting.coins(request.amount)} t'ont été rendus.",
            )

    async def close_card(self, request: requests.Request, status: str, text: str) -> None:
        """Write the decision on the staff card and drop its buttons. A card gone is no error."""
        if not request.staff_channel_id or not request.staff_message_id:
            return
        channel = self.bot.get_channel(request.staff_channel_id)
        if channel is None:
            return
        try:
            message = await channel.fetch_message(request.staff_message_id)  # type: ignore[union-attr]
            embed = message.embeds[0] if message.embeds else discord.Embed()
            await message.edit(embed=requests_ui.decided_embed(embed, status, text), view=None)
        except discord.HTTPException as exc:
            logger.info(f"Shop requests: staff card of request {request.id} not updated: {exc}")

    async def tell(self, guild: Any, user_id: int, text: str) -> None:
        """A private message to the member; closed DMs are fine."""
        member = guild.get_member(user_id) if guild is not None else None
        if member is None:
            return
        try:
            await member.send(text, allowed_mentions=requests_ui.NO_MENTIONS)
        except discord.HTTPException:
            pass

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        """A custom role leaves with its member."""
        role_id = await requests.drop_custom_role(member.guild.id, member.id)
        role = member.guild.get_role(role_id) if role_id else None
        if role is None:
            return
        try:
            await role.delete(reason="Rôle perso : le membre a quitté le serveur")
        except discord.HTTPException as exc:
            logger.warning(f"Shop requests: could not delete the custom role of {member.id}: {exc}")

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

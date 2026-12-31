"""Levels: XP from messages and voice, level-ups (coins, roles, announcements).

Nothing happens until a season is open (/saison-admin lancer): the season and the config are
cached and refreshed every minute by the voice ticker, so a message never costs a lookup.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import functools
import io
import time
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks
from discord.utils import utcnow
from loguru import logger

from bot.cogs.achievements import service as achievements
from bot.cogs.currency import service as currency
from bot.cogs.currency.leaderboard import mark_dirty as mark_coins_dirty
from bot.cogs.currency.leaderboard import refresh_currency_panel
from bot.cogs.levels import cards, rules, schedule, seasons, service
from bot.cogs.levels.service import XpChange
from bot.cogs.shop import faces
from bot.cogs.shop import service as shop_service
from bot.db.client import get_pool

PARIS = ZoneInfo("Europe/Paris")
AVATAR_TIMEOUT = 5.0
NO_MENTIONS = discord.AllowedMentions.none()


def paris_today() -> dt.date:
    return dt.datetime.now(PARIS).date()


def _listener_view(member: Any) -> Any:
    voice = member.voice
    return SimpleNamespace(bot=member.bot, deaf=bool(voice and voice.deaf), self_deaf=bool(voice and voice.self_deaf))


def name_color(member: Any) -> tuple[int, int, int]:
    color = getattr(member, "color", None)
    if not color or not color.value:
        return (247, 245, 240)
    return color.to_rgb()


class ConfirmView(discord.ui.View):
    """An ephemeral yes/no: season changes empty every wallet, one misclick is too many."""

    def __init__(self, author_id: int) -> None:
        super().__init__(timeout=60)
        self.author_id = author_id
        self.confirmed: bool | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.author_id

    @discord.ui.button(label="Confirmer", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.confirmed = True
        await interaction.response.edit_message(content="⏳ En cours…", view=None)
        self.stop()

    @discord.ui.button(label="Annuler", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.confirmed = False
        await interaction.response.edit_message(content="Annulé.", view=None)
        self.stop()


FAILED = "❌ Erreur, rien n'a changé (la saison est faite d'un bloc). Détails dans les logs du bot."
LAUNCH_ERRORS = {
    "season_open": "Une saison est déjà en cours (`/saison-admin statut`).",
    "markets_open": "Des paris sont encore ouverts ou verrouillés : règle-les avant (leurs mises seraient perdues).",
}
ADMIN = discord.Permissions(administrator=True)
# A check reads every metric since launch (~15 queries): once per member per 10 min is plenty,
# the night sweep catches the rest.
ACHIEVEMENT_CHECK_EVERY = 600.0


class LevelsCog(commands.Cog):
    season_admin = app_commands.Group(
        name="saison-admin", description="Saisons de niveaux (admins).", default_permissions=ADMIN, guild_only=True
    )
    xp_admin = app_commands.Group(
        name="xp-admin", description="Corriger l'XP d'un membre (admins).", default_permissions=ADMIN, guild_only=True
    )

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._season: Any = None
        self._config: Any = None
        self._last_message: dict[int, float] = {}
        self._achievement_check: dict[int, float] = {}

    @property
    def guild_id(self) -> int:
        return self.bot.config.guild_id  # type: ignore[attr-defined]

    async def cog_load(self) -> None:
        self.voice_ticker.start()

    async def cog_unload(self) -> None:
        self.voice_ticker.cancel()

    async def refresh(self) -> None:
        self._season = await service.active_season(self.guild_id)
        self._config = await service.get_config(self.guild_id)

    # --- messages ----------------------------------------------------------------------------

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None or message.guild.id != self.guild_id:
            return
        if self._season is None:
            return
        excluded = (self._config or {}).get("excluded_channel_ids") or []
        # A thread counts as its parent channel: excluding #spam excludes its threads too.
        if message.channel.id in excluded or getattr(message.channel, "parent_id", None) in excluded:
            return
        if not rules.message_counts(message.content or "", bool(message.attachments)):
            return
        now, uid = time.monotonic(), message.author.id
        if now - self._last_message.get(uid, -rules.MESSAGE_COOLDOWN) < rules.MESSAGE_COOLDOWN:
            return
        self._last_message[uid] = now
        async with get_pool().acquire() as conn:
            async with conn.transaction():
                if not await service.mark_message_xp(conn, self.guild_id, uid):
                    return
                change = await service.add_xp(conn, self.guild_id, uid, rules.MESSAGE_XP)
        await self.apply(message.guild, change)
        if now - self._achievement_check.get(uid, -ACHIEVEMENT_CHECK_EVERY) >= ACHIEVEMENT_CHECK_EVERY:
            self._achievement_check[uid] = now
            achievements.poke(self.guild_id, uid)  # message minutes, levels, and whatever else moved

    # --- voice -------------------------------------------------------------------------------

    @tasks.loop(minutes=1)
    async def voice_ticker(self) -> None:
        # Never let an exception escape: tasks.loop stops for good after one.
        try:
            guild = self.bot.get_guild(self.guild_id)
            if guild is not None:
                await self.run_scheduled_launch(guild)
            await self.refresh()
            if guild is not None:
                await self.voice_pass(guild)
        except Exception:
            logger.exception("Levels: voice tick failed")

    @voice_ticker.before_loop
    async def before_voice_ticker(self) -> None:
        await self.bot.wait_until_ready()

    async def voice_pass(self, guild: discord.Guild) -> None:
        if self._season is None:
            return
        day = paris_today()
        for channel in guild.voice_channels:
            if guild.afk_channel is not None and channel == guild.afk_channel:
                continue
            listeners = [m for m in channel.members if rules.is_listener(_listener_view(m))]
            if len(listeners) < 2:
                continue
            for member in listeners:
                try:
                    change = None
                    async with get_pool().acquire() as conn:
                        async with conn.transaction():
                            index = await service.voice_minute(conn, guild.id, member.id, day)
                            xp = rules.voice_xp(index)
                            if xp:
                                change = await service.add_xp(conn, guild.id, member.id, xp)
                    if change is not None:
                        await self.apply(guild, change)
                except Exception:
                    logger.exception(f"Levels: voice minute failed for {member.id}")

    # --- level-ups ---------------------------------------------------------------------------

    async def apply(self, guild: discord.Guild, change: XpChange) -> None:
        """Pay season levels, swap the global level role, announce. Safe to call twice."""
        season = self._season
        levelled_up = season is not None and change.new_season > change.old_season
        old_tier, new_tier = rules.role_tier(change.old_global), rules.role_tier(change.new_global)
        if not levelled_up and old_tier == new_tier:
            return

        paid = 0
        if levelled_up:
            # Every level up to the new one that the ledger does not show as paid: a crash between
            # the XP commit and this payout is caught up at the next level-up. The wallet lock
            # comes first, so a message and a voice minute crossing the same level pay it once.
            async with get_pool().acquire() as conn:
                async with conn.transaction():
                    await currency.get_balance_locked(conn, guild_id=guild.id, user_id=change.user_id)
                    # The cached season may have just been closed by `terminer` (which locks the row
                    # FOR UPDATE): levels of a finished season are not paid into the next one.
                    live = await conn.fetchrow(
                        "SELECT number FROM seasons WHERE guild_id = $1 AND ended_at IS NULL FOR SHARE", guild.id
                    )
                    current = live is not None and live["number"] == season["number"]
                    done = await service.paid_levels(conn, change.user_id, season["number"]) if current else set()
                    for level, coins in rules.season_rewards(0, change.new_season) if current else []:
                        if level in done:
                            continue
                        await currency.adjust(
                            conn,
                            guild_id=guild.id,
                            user_id=change.user_id,
                            amount=coins,
                            reason=f"level_reward:{season['number']}:{level}",
                        )
                        paid += coins
            if paid:
                mark_coins_dirty(self.bot)

        member = guild.get_member(change.user_id)
        if member is None:
            return
        role = None
        if new_tier != old_tier:
            role = await self._swap_role(guild, member, new_tier)
        elif new_tier is not None and not self._wears_tier(member, new_tier):
            # A role Discord refused earlier (hierarchy) is retried at every level-up, silently.
            await self._swap_role(guild, member, new_tier)
        tier_up = new_tier is not None and (old_tier is None or new_tier > old_tier)
        await self._announce(guild, member, change, role, tier_up, paid)

    def _wears_tier(self, member: Any, tier: int) -> bool:
        wanted = service.role_ids(self._config).get(tier)
        return wanted is None or any(r.id == wanted for r in member.roles)

    async def _swap_role(self, guild: discord.Guild, member: Any, tier: int | None) -> Any:
        ids = service.role_ids(self._config)
        role = guild.get_role(ids[tier]) if tier is not None and tier in ids else None
        stale = [r for r in member.roles if r.id in ids.values() and (role is None or r.id != role.id)]
        try:
            if role is not None:
                await member.add_roles(role, reason=f"Niveau global {tier}")
            for old in stale:
                await member.remove_roles(old, reason="Palier de niveau remplacé")
        except discord.HTTPException as e:
            logger.warning(f"Levels: could not update level roles of {member.id}: {e}")
        return role

    async def _announce(
        self, guild: discord.Guild, member: Any, change: XpChange, role: Any, tier_up: bool, coins: int
    ) -> None:
        cfg = self._config or {}
        private = bool(cfg.get("private"))
        target = member if private else guild.get_channel(cfg.get("announce_channel_id") or 0)
        if target is None:
            return
        try:
            if tier_up:
                try:
                    look = (await shop_service.looks(guild.id, [member.id])).get(member.id)
                except Exception:  # the plain card rather than no announcement
                    logger.exception("Levels: could not load the member's look for the level card")
                    look = None
                data = await asyncio.to_thread(
                    functools.partial(
                        cards.render_level_card,
                        faces.drawable_name(member.display_name, member.name),
                        name_color(member),
                        change.new_global,
                        role.name if role is not None else None,
                        coins,
                        await self._avatar(member),
                        frame=look.frame if look else None,
                        title=look.title if look else None,
                    )
                )
                await target.send(
                    f"**{member.display_name}** atteint le niveau global {change.new_global} !",
                    file=discord.File(io.BytesIO(data), filename="niveau.png"),
                    allowed_mentions=NO_MENTIONS,
                )
            elif change.new_season > change.old_season:
                await target.send(
                    f"**{member.display_name}** passe niveau {change.new_season} (saison) · +{coins} pièces",
                    allowed_mentions=NO_MENTIONS,
                )
        except discord.HTTPException as e:
            logger.warning(f"Levels: could not announce the level-up of {member.id}: {e}")

    # --- administration ------------------------------------------------------------------------

    async def admin_adjust(
        self, guild: discord.Guild, user_id: int, amount: int, *, author_id: int, motif: str
    ) -> XpChange:
        """Add or remove XP on both counters (never below zero), then pay and announce as usual."""
        async with get_pool().acquire() as conn:
            async with conn.transaction():
                change = await service.add_xp(conn, guild.id, user_id, amount)
        logger.info(f"Levels: {author_id} changed the XP of {user_id} by {amount} ({motif})")
        await self.apply(guild, change)
        return change

    async def run_scheduled_launch(self, guild: discord.Guild) -> None:
        """Open the season set by /saison-admin programmer once its time has come."""
        when = await schedule.get_launch(guild.id)
        if when is None or utcnow() < when:
            return
        if await service.active_season(guild.id) is not None:
            await schedule.clear_launch(guild.id)  # launched by hand in the meantime
            return
        voided = await schedule.void_open_markets(self.bot, guild.id)
        result = await seasons.launch(guild.id)
        logger.info(f"Levels: scheduled launch: {result} ({voided} bet(s) cancelled)")
        if result == "markets_open":
            return  # a bet opened in the same second: next minute's tick cancels it and retries
        await schedule.clear_launch(guild.id)
        if result == "ok":
            await self.after_launch(guild.id)
            await self.announce_launch(guild)

    async def after_launch(self, guild_id: int) -> None:
        """Everything the old economy still showed switches over: boards, coin panel, caches."""
        await self.refresh()
        mark_coins_dirty(self.bot)
        try:
            await refresh_currency_panel(self.bot, guild_id)
        except Exception:
            logger.exception("Levels: could not rewrite the currency panel after the launch")
        rankings = self.bot.cogs.get("RankingsCog")
        if rankings is not None:
            try:
                await rankings.activate(guild_id)  # type: ignore[attr-defined]
            except Exception:
                logger.exception("Levels: could not publish the rankings after the launch")
        await self._refresh_showcase(guild_id)

    async def _refresh_showcase(self, guild_id: int) -> None:
        """The shop window shows the opening date, then the catalogue once the season is open."""
        shop = self.bot.cogs.get("ShopCog")
        if shop is None:
            return
        try:
            await shop.refresh_showcase(guild_id)  # type: ignore[attr-defined]
        except Exception:
            logger.exception("Levels: could not refresh the shop window")

    async def announce_launch(self, guild: discord.Guild) -> None:
        channel = guild.get_channel((self._config or {}).get("announce_channel_id") or 0)
        if channel is None:
            return
        try:
            await channel.send(
                "🎉 **La saison 1 commence !** Pièces et XP repartent de zéro pour tout le monde. "
                "`/profil` pour ton niveau, `/boutique` pour dépenser tes pièces, `/help` pour le reste.",
                allowed_mentions=NO_MENTIONS,
            )
        except discord.HTTPException as e:
            logger.warning(f"Levels: could not announce the launch: {e}")

    async def _redraw_boards(self, guild_id: int) -> None:
        """Every balance and the season just changed: redraw #classements and the coin board now
        rather than at the next hourly tick, or members see last season's figures for an hour."""
        mark_coins_dirty(self.bot)
        rankings = self.bot.cogs.get("RankingsCog")
        if rankings is None:
            return
        try:
            await rankings.refresh_boards(guild_id)  # type: ignore[attr-defined]
        except Exception:
            logger.exception("Levels: could not redraw the rankings after a season change")

    async def _confirm(self, interaction: discord.Interaction, text: str) -> bool:
        view = ConfirmView(interaction.user.id)
        await interaction.response.send_message(text, view=view, ephemeral=True)
        await view.wait()
        if view.confirmed is None:
            await interaction.edit_original_response(content="Temps écoulé, rien n'a changé.", view=None)
        return bool(view.confirmed)

    @season_admin.command(name="lancer", description="Lancer la saison 1 : remet toutes les pièces et l'XP à zéro.")
    async def season_launch(self, interaction: discord.Interaction) -> None:
        if not await self._confirm(
            interaction,
            "⚠️ **Lancer la saison** remet **toutes les pièces et toute l'XP à zéro** (la maison garde sa réserve). "
            "Les paris doivent être réglés. Confirmer ?",
        ):
            return
        try:
            result = await seasons.launch(interaction.guild_id)
        except Exception:
            logger.exception("Levels: season launch failed")
            await interaction.edit_original_response(content=FAILED, view=None)
            return
        await self.refresh()
        if result == "ok":
            await schedule.clear_launch(interaction.guild_id)
            await self.after_launch(interaction.guild_id)
        text = "✅ Saison lancée : tout le monde repart de zéro." if result == "ok" else LAUNCH_ERRORS[result]
        await interaction.edit_original_response(content=text, view=None)
        logger.info(f"Levels: season launch by {interaction.user.id}: {result}")

    @season_admin.command(name="terminer", description="Clore la saison : fige le classement, ouvre la suivante.")
    async def season_finish(self, interaction: discord.Interaction) -> None:
        if not await self._confirm(
            interaction,
            "⚠️ **Terminer la saison** fige le classement, remet l'XP de saison et **toutes les pièces à zéro**, "
            "puis ouvre la saison suivante. Le niveau global est conservé. Confirmer ?",
        ):
            return
        try:
            if await seasons.open_markets(interaction.guild_id):
                await interaction.edit_original_response(content=LAUNCH_ERRORS["markets_open"], view=None)
                return
            closed = await seasons.finish(interaction.guild_id)
        except Exception:
            logger.exception("Levels: season finish failed")
            await interaction.edit_original_response(content=FAILED, view=None)
            return
        await self.refresh()
        if closed is not None:
            await self._redraw_boards(interaction.guild_id)
        text = (
            f"✅ Saison {closed} terminée, saison {closed + 1} ouverte."
            if closed is not None
            else "Aucune saison en cours, ou des paris viennent d'être ouverts : rien n'a changé."
        )
        await interaction.edit_original_response(content=text, view=None)
        logger.info(f"Levels: season finish by {interaction.user.id}: {closed}")

    @season_admin.command(
        name="programmer", description="Lancer la saison 1 automatiquement à une date (heure de Paris)."
    )
    @app_commands.describe(date="JJ/MM/AAAA, par exemple 01/01/2027", heure="HH:MM ou 20h, heure de Paris")
    async def season_schedule(self, interaction: discord.Interaction, date: str, heure: str = "00:00") -> None:
        when = schedule.parse_paris(date, heure)
        if when is None:
            await interaction.response.send_message(
                "Date ou heure illisible : `01/01/2027` et `00:00`.", ephemeral=True
            )
            return
        if when <= utcnow():
            await interaction.response.send_message("Cette date est déjà passée.", ephemeral=True)
            return
        if await service.active_season(interaction.guild_id) is not None:
            await interaction.response.send_message(LAUNCH_ERRORS["season_open"], ephemeral=True)
            return
        await schedule.set_launch(interaction.guild_id, when, interaction.user.id)
        await self._refresh_showcase(interaction.guild_id)
        logger.info(f"Levels: launch scheduled for {when} by {interaction.user.id}")
        await interaction.response.send_message(
            f"⏰ Saison 1 programmée le **{schedule.paris_label(when)}** (heure de Paris). À ce moment, le bot "
            "annule et rembourse les paris encore ouverts, remet **toutes les pièces et l'XP à zéro**, publie "
            "les classements et l'annonce. `/saison-admin deprogrammer` pour annuler.",
            ephemeral=True,
        )

    @season_admin.command(name="deprogrammer", description="Annuler le lancement programmé.")
    async def season_unschedule(self, interaction: discord.Interaction) -> None:
        when = await schedule.get_launch(interaction.guild_id)
        await schedule.clear_launch(interaction.guild_id)
        await self._refresh_showcase(interaction.guild_id)
        text = f"Lancement du {schedule.paris_label(when)} annulé." if when else "Aucun lancement n'était programmé."
        await interaction.response.send_message(text, ephemeral=True)

    @season_admin.command(name="statut", description="Voir la saison en cours.")
    async def season_status(self, interaction: discord.Interaction) -> None:
        season = await service.active_season(interaction.guild_id)
        if season is None:
            text = "Aucune saison en cours : l'XP ne compte pas. `/saison-admin lancer` pour démarrer."
            when = await schedule.get_launch(interaction.guild_id)
            if when is not None:
                text += f"\n⏰ Lancement programmé le **{schedule.paris_label(when)}** (heure de Paris)."
        else:
            started = season["started_at"].astimezone(PARIS).strftime("%d/%m/%Y %H:%M")
            text = f"Saison **{season['number']}** en cours depuis le {started}."
        markets = await seasons.open_markets(interaction.guild_id)
        if markets:
            text += f"\n{len(markets)} pari(s) ouvert(s) : à régler avant de terminer la saison."
        await interaction.response.send_message(text, ephemeral=True)

    @xp_admin.command(name="ajouter", description="Donner de l'XP à un membre (saison et global).")
    @app_commands.describe(membre="Membre", montant="XP à ajouter", motif="Pourquoi (journalisé)")
    async def xp_add(
        self,
        interaction: discord.Interaction,
        membre: discord.Member,
        montant: app_commands.Range[int, 1, 100_000],
        motif: str,
    ) -> None:
        await self._xp_admin(interaction, membre, montant, motif)

    @xp_admin.command(name="retirer", description="Retirer de l'XP à un membre (jamais sous zéro).")
    @app_commands.describe(membre="Membre", montant="XP à retirer", motif="Pourquoi (journalisé)")
    async def xp_remove(
        self,
        interaction: discord.Interaction,
        membre: discord.Member,
        montant: app_commands.Range[int, 1, 100_000],
        motif: str,
    ) -> None:
        await self._xp_admin(interaction, membre, -montant, motif)

    async def _xp_admin(
        self, interaction: discord.Interaction, member: discord.Member, amount: int, motif: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        change = await self.admin_adjust(
            interaction.guild, member.id, amount, author_id=interaction.user.id, motif=motif
        )
        season_xp, global_xp = await service.member_xp(interaction.guild_id, member.id)
        await interaction.followup.send(
            f"{'+' if amount > 0 else ''}{amount} XP pour {member.mention} : niveau de saison {change.new_season} "
            f"({season_xp} XP), niveau global {change.new_global} ({global_xp} XP).",
            ephemeral=True,
            allowed_mentions=NO_MENTIONS,
        )

    @staticmethod
    async def _avatar(member: Any) -> bytes | None:
        try:
            asset = member.display_avatar.replace(size=256, format="png")
            return await asyncio.wait_for(asset.read(), AVATAR_TIMEOUT)
        except (discord.HTTPException, aiohttp.ClientError, TimeoutError, ValueError, AttributeError):
            return None


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(LevelsCog(bot))

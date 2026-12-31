"""/profil: a member's levels as an image."""

from __future__ import annotations

import asyncio
import io
import json
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands
from loguru import logger

from bot.cogs.levels import rules, service
from bot.cogs.levels.cog import LevelsCog, name_color
from bot.cogs.loldle import catalog as loldle_catalog
from bot.cogs.loldle import collection as loldle_collection
from bot.cogs.profile.card import ProfileData, favourite_lane, render_profile
from bot.cogs.shop import faces
from bot.cogs.shop import service as shop_service
from bot.db.client import get_pool

NOT_STARTED = "Les niveaux démarrent avec la grande mise à jour."


class CollectionView(discord.ui.View):
    """Under the /profil card: the shown member's LoLdle collection and achievements, in private."""

    def __init__(self, guild_id: int, member_id: int, achievements: Any = None) -> None:
        super().__init__(timeout=14 * 60)
        self.guild_id, self.member_id, self.page = guild_id, member_id, 0
        self.achievements = achievements
        button = discord.ui.Button(label="Collection", emoji="📚", style=discord.ButtonStyle.secondary)
        button.callback = self.show
        self.add_item(button)
        if achievements is not None:
            trophies = discord.ui.Button(label="Succès", emoji="🏆", style=discord.ButtonStyle.secondary)
            trophies.callback = self.show_achievements
            self.add_item(trophies)

    async def show_achievements(self, interaction: discord.Interaction) -> None:
        text = await self.achievements.progress(self.guild_id, self.member_id)
        await interaction.response.send_message(text, ephemeral=True)

    async def _text(self, page: int) -> tuple[str, int]:
        champions = loldle_catalog.load()
        entries = await loldle_collection.collection(self.guild_id, self.member_id)
        names = {cid: c.name for cid, c in champions.items()}
        return loldle_collection.collection_text(entries, total=len(champions), page=page, names=names)

    async def show(self, interaction: discord.Interaction) -> None:
        text, pages = await self._text(0)
        view = _CollectionPages(self, pages) if pages > 1 else discord.utils.MISSING
        await interaction.response.send_message(text, view=view, ephemeral=True)


class _CollectionPages(discord.ui.View):
    def __init__(self, source: CollectionView, pages: int) -> None:
        super().__init__(timeout=14 * 60)
        self.source, self.pages, self.page = source, pages, 0
        for label, step in (("◀", -1), ("▶", 1)):
            button = discord.ui.Button(label=label)
            button.callback = self._turn(step)
            self.add_item(button)

    def _turn(self, step: int):
        async def turn(interaction: discord.Interaction) -> None:
            self.page = (self.page + step) % self.pages
            text, _ = await self.source._text(self.page)
            await interaction.response.edit_message(content=text, view=self)

        return turn


class ProfileCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def lol_section(self, guild_id: int, member: Any) -> tuple[str | None, str | None]:
        """(rank, favourite lane) when customs run and the member is linked to lol-amis.
        Any failure hides the section: the profile must never error because lol-amis is down."""
        customs = self.bot.cogs.get("CustomsCog")
        if customs is None or getattr(customs, "client", None) is None:
            return None, None
        try:
            person = await customs.person_of(member.id, fresh=False)
            if person is None:
                return None, None
            # Only the games this person played in, not the whole server's history.
            rows = await get_pool().fetch(
                """
                SELECT g.teams FROM custom_games g JOIN customs c ON c.id = g.custom_id
                WHERE c.guild_id = $1 AND (g.teams -> 'blue' @> $2::jsonb OR g.teams -> 'red' @> $2::jsonb)
                """,
                guild_id,
                json.dumps([{"person_id": person.id}]),
            )
            return person.rank_label or None, favourite_lane(rows, person.id)
        except Exception as e:
            logger.warning(f"Profile: LoL section hidden for {member.id}: {e}")
            return None, None

    async def build(self, guild: discord.Guild, member: Any, season: Any) -> ProfileData:
        season_xp, global_xp = await service.member_xp(guild.id, member.id)
        level, in_level, needed = rules.progress(season_xp)
        global_level = rules.level_of(global_xp)
        ranked = await service.rank_of(guild.id, member.id, "season_xp")
        tier = rules.role_tier(global_level)
        role = None
        if tier is not None:
            role_id = service.role_ids(await service.get_config(guild.id)).get(tier)
            role = guild.get_role(role_id) if role_id else None
        lol_rank, lol_lane = await self.lol_section(guild.id, member)
        return ProfileData(
            name=faces.drawable_name(member.display_name, member.name),
            color=name_color(member),
            global_level=global_level,
            role_name=role.name if role is not None else None,
            season_number=int(season["number"]),
            season_level=level,
            season_rank=ranked[0] if ranked else None,
            season_xp_in_level=in_level,
            season_xp_needed=needed,
            lol_rank=lol_rank,
            lol_lane=lol_lane,
        )

    async def _card(self, guild: discord.Guild, member: Any, season: Any) -> bytes:
        shop = self.bot.cogs.get("ShopCog")
        if shop is not None:  # dressed in what the member bought (frame, background, title, badges)
            style = await shop_service.get_style(guild.id, member.id)
            return await shop.render_card(guild, member, style, preview=False)
        data = await self.build(guild, member, season)
        avatar = await LevelsCog._avatar(member)
        return await asyncio.to_thread(render_profile, data, avatar)

    @app_commands.command(
        name="profil", description="Ton profil (ou celui d'un membre) : niveaux et rang, visible de toi seul."
    )
    @app_commands.describe(membre="Le membre à afficher (toi par défaut)")
    @app_commands.guild_only()
    async def profile(self, interaction: discord.Interaction, membre: discord.Member | None = None) -> None:
        season = await service.active_season(interaction.guild_id)
        if season is None:
            await interaction.response.send_message(NOT_STARTED, ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        member = membre or interaction.user
        try:
            png = await self._card(interaction.guild, member, season)
        except Exception:
            logger.exception(f"Profile: could not draw the card of {member.id}")
            await interaction.followup.send("❌ Impossible d'afficher le profil pour l'instant.", ephemeral=True)
            return
        await interaction.followup.send(
            file=discord.File(io.BytesIO(png), filename="profil.png"),
            view=CollectionView(interaction.guild_id, member.id, self.bot.cogs.get("AchievementsCog")),
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ProfileCog(bot))

"""/profil: a member's levels as an image."""

from __future__ import annotations

import asyncio
import io
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands
from loguru import logger

from bot.cogs.levels import rules, service
from bot.cogs.levels.cog import LevelsCog, name_color
from bot.cogs.profile.card import ProfileData, favourite_lane, render_profile
from bot.db.client import get_pool

NOT_STARTED = "Les niveaux démarrent avec la grande mise à jour."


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
            rows = await get_pool().fetch(
                "SELECT g.teams FROM custom_games g JOIN customs c ON c.id = g.custom_id WHERE c.guild_id = $1",
                guild_id,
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
            name=member.display_name,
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
        data = await self.build(interaction.guild, member, season)
        avatar = await LevelsCog._avatar(member)
        png = await asyncio.to_thread(render_profile, data, avatar)
        await interaction.followup.send(file=discord.File(io.BytesIO(png), filename="profil.png"), ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ProfileCog(bot))

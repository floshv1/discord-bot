"""Achievements: unlocked after the events that can earn them and by a sweep every night at 4 h."""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import discord
from discord.ext import commands, tasks
from loguru import logger

from bot.cogs.achievements import catalog, service
from bot.cogs.achievements.catalog import Achievement
from bot.cogs.levels import service as levels_service

PARIS = ZoneInfo("Europe/Paris")
ACHIEVEMENT_BADGE = "achievement:"
SEASON_BADGE = "season:"


class AchievementsCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @property
    def guild_id(self) -> int:
        return self.bot.config.guild_id  # type: ignore[attr-defined]

    async def cog_load(self) -> None:
        service.set_runner(self.check_and_announce)
        self.night_sweep.start()

    async def cog_unload(self) -> None:
        service.set_runner(None)
        self.night_sweep.cancel()

    async def announce(self, user_id: int, unlocked: list[Achievement]) -> None:
        user = self.bot.get_user(user_id)
        if user is None:
            return
        for achievement in unlocked:
            try:
                await user.send(f"🏆 Succès débloqué : **{achievement.name}** (+{achievement.coins} 🪙)")
            except discord.HTTPException:
                return  # DMs closed: the coins are paid all the same

    async def check_and_announce(self, guild_id: int, user_id: int) -> None:
        # Before the first season, prod is still the old bot: no unlocks, no "+100" DMs.
        if await levels_service.active_season(guild_id) is None:
            return
        unlocked = await service.check(guild_id, user_id)
        if unlocked:
            await self.announce(user_id, unlocked)

    @tasks.loop(time=dt.time(4, 0, tzinfo=PARIS))
    async def night_sweep(self) -> None:
        """Everyone, every night: catches what no event checked (voice hours, a missed hook)."""
        try:
            if await levels_service.active_season(self.guild_id) is None:
                return
            today = dt.datetime.now(PARIS).date()
            if today.weekday() == 0:
                guild = self.bot.get_guild(self.guild_id)
                afk = guild.afk_channel.id if guild and guild.afk_channel else None
                await service.record_podium(self.guild_id, today - dt.timedelta(days=7), afk)
            done = await service.all_unlocked(self.guild_id)
            for user_id, values in (await service.metrics(self.guild_id, None)).items():
                if user_id == service.currency_service.HOUSE_USER_ID:
                    continue
                keys = catalog.unlockable(values, done.get(user_id, set()))
                if keys:
                    await self.announce(user_id, await service.unlock(self.guild_id, user_id, keys))
        except Exception:
            logger.exception("Achievements: night sweep failed")

    @night_sweep.before_loop
    async def _before_sweep(self) -> None:
        await self.bot.wait_until_ready()

    # --- what the profile shows ---------------------------------------------------------------

    async def progress(self, guild_id: int, user_id: int) -> str:
        return catalog.progress_text(await service.unlocked_keys(guild_id, user_id))

    async def badge_options(self, guild_id: int, user_id: int) -> list[tuple[str, str]]:
        """(label, value) of every badge the member may wear: unlocked achievements, past seasons."""
        unlocked = await service.unlocked_keys(guild_id, user_id)
        options = [(a.name, ACHIEVEMENT_BADGE + a.key) for a in catalog.ACHIEVEMENTS if a.key in unlocked]
        options += [(f"Saison {n}", f"{SEASON_BADGE}{n}") for n in await service.season_badges(guild_id, user_id)]
        return options

    async def badge_labels(self, guild_id: int, keys: list[str]) -> list[str]:
        labels = []
        for key in keys:
            if key.startswith(ACHIEVEMENT_BADGE) and key.removeprefix(ACHIEVEMENT_BADGE) in catalog.BY_KEY:
                labels.append(catalog.BY_KEY[key.removeprefix(ACHIEVEMENT_BADGE)].name)
            elif key.startswith(SEASON_BADGE) and key.removeprefix(SEASON_BADGE).isdigit():
                labels.append(f"Saison {key.removeprefix(SEASON_BADGE)}")
        return labels


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AchievementsCog(bot))

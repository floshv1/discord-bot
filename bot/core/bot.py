import discord
from discord.ext import commands
from loguru import logger

from bot.core.command_sync import purge_stale_global_commands
from bot.core.config import Config
from bot.core.errors import handle_app_command_error
from bot.db.activity_role import ensure_activity_role
from bot.db.client import create_pool, run_migrations
from bot.db.models import load_all_migrations

COGS = [
    "bot.cogs.logs.cog",
    "bot.cogs.moderation.cog",
    "bot.cogs.voice.cog",
    "bot.cogs.birthday.cog",
    "bot.cogs.music.cog",
    "bot.cogs.currency.cog",
    "bot.cogs.betting.cog",
    "bot.cogs.announce.cog",
    "bot.cogs.customs.cog",
    "bot.cogs.loldle.cog",
    "bot.cogs.wrapped.cog",
    "bot.cogs.levels.cog",
    "bot.cogs.profile.cog",
    "bot.cogs.rankings.cog",
    "bot.cogs.shop.cog",
    "bot.cogs.achievements.cog",
    "bot.cogs.setup.cog",
    "bot.cogs.help.cog",
]


class DiscordBot(commands.Bot):
    def __init__(self, config: Config) -> None:
        self.config = config

        intents = discord.Intents.default()
        intents.members = True  # privileged — enable in Dev Portal
        intents.message_content = True  # privileged — enable in Dev Portal
        intents.voice_states = True
        intents.invites = True
        intents.moderation = True

        super().__init__(command_prefix=[], intents=intents)

    async def setup_hook(self) -> None:
        # Without this, any unhandled exception in a command leaves the member staring at
        # "The application did not respond" (or a spinner that never resolves).
        self.tree.on_error = handle_app_command_error

        pool = await create_pool(self.config.database_url)
        await run_migrations(pool, load_all_migrations())
        # Best-effort and after the migrations (the grants need the tables): it logs its own
        # failure and must never keep the bot from booting.
        await ensure_activity_role(pool, self.config.activity_db_password)

        for cog in COGS:
            await self.load_extension(cog)
            logger.info(f"Loaded cog: {cog}")

        guild = discord.Object(id=self.config.guild_id)
        self.tree.clear_commands(guild=guild)
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)
        logger.info(f"Slash commands synced to guild {self.config.guild_id}.")

        self.tree.clear_commands(guild=None)
        # No bulk overwrite: it would wipe the Activity Entry Point command. Housekeeping
        # must not block boot, so a failure is only logged.
        try:
            await purge_stale_global_commands(self.http, self.application_id)
        except discord.HTTPException as err:
            logger.warning(f"Could not purge stale global commands: {err}")

    async def on_ready(self) -> None:
        logger.info(f"Bot ready — logged in as {self.user} ({self.user.id})")

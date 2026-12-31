"""#classements: three boards redrawn every hour, and a "Ma position" button.

1. Season XP podium (image)   2. Voice podium, 7 rolling days, AFK excluded (image)
3. Text tops: global level top 10 and FloshCoins top 10 (the house excluded).
"""

from __future__ import annotations

import asyncio
import io
from typing import Any

import asyncpg
import discord
from discord.ext import commands, tasks
from loguru import logger

from bot.cogs.currency import service as currency
from bot.cogs.currency.embeds import CURRENCY_EMOJI, CURRENCY_NAME
from bot.cogs.levels import rules, service
from bot.cogs.levels.cog import LevelsCog, name_color
from bot.cogs.rankings.podium import PodiumEntry, render_podium
from bot.cogs.shop import faces
from bot.cogs.shop import service as shop_service
from bot.core.discord_utils import publish
from bot.db.client import get_pool

MY_POSITION_ID = "rankings:me"
FOOTER = "Mis à jour toutes les heures"


def _fmt(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _ordinal(rank: int) -> str:
    return "1er" if rank == 1 else f"{rank}e"


def _hours(seconds: float) -> str:
    minutes = int(seconds // 60)
    return f"{minutes // 60} h {minutes % 60:02d}"


async def voice_week(guild_id: int, afk_channel_id: int | None, limit: int = 5) -> list[asyncpg.Record]:
    """Voice time over the last 7 days; a session straddling the window counts its part inside it."""
    return await get_pool().fetch(
        """
        SELECT user_id,
               SUM(EXTRACT(EPOCH FROM (
                   COALESCE(ended_at, NOW()) - GREATEST(started_at, NOW() - INTERVAL '7 days')
               ))) AS seconds
        FROM voice_sessions
        WHERE guild_id = $1 AND channel_id <> $2 AND COALESCE(ended_at, NOW()) > NOW() - INTERVAL '7 days'
        GROUP BY user_id ORDER BY seconds DESC LIMIT $3
        """,
        guild_id,
        afk_channel_id or 0,
        limit,
    )


async def coins_top(guild_id: int, limit: int = 10) -> list[asyncpg.Record]:
    return await get_pool().fetch(
        "SELECT user_id, balance FROM currency_wallets WHERE guild_id = $1 AND user_id <> $2 AND balance > 0 "
        "ORDER BY balance DESC, user_id LIMIT $3",
        guild_id,
        currency.HOUSE_USER_ID,
        limit,
    )


async def my_position(guild: Any, guild_id: int, user_id: int) -> str:
    ranked = await service.rank_of(guild_id, user_id, "season_xp")
    if ranked is None:
        return "Tu n'as pas encore d'XP cette saison."
    rank, xp = ranked
    text = f"Tu es {_ordinal(rank)} en saison ({_fmt(xp)} XP)"
    if rank > 1:
        ahead = [r for r in await service.top_season(guild_id, rank) if r["xp"] > xp]
        if ahead:
            target = ahead[-1]
            member = guild.get_member(target["user_id"])
            name = member.display_name if member else "le membre devant toi"
            text += f", à {_fmt(target['xp'] - xp)} XP de {name}"
    return text + "."


async def retire_old_boards(guild_id: int) -> None:
    """Stop the old voice and coin leaderboards. The currency row also holds the claim panel
    (and tells /help the coins exist), so only its two board messages are detached."""
    pool = get_pool()
    await pool.execute("DELETE FROM voice_leaderboard WHERE guild_id = $1", guild_id)
    await pool.execute(
        "UPDATE currency_leaderboard SET message_id = NULL, pnl_message_id = NULL WHERE guild_id = $1", guild_id
    )


class MyPositionView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(label="Ma position", style=discord.ButtonStyle.primary, custom_id=MY_POSITION_ID)
    async def me(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        text = await my_position(interaction.guild, interaction.guild_id, interaction.user.id)
        await interaction.response.send_message(text, ephemeral=True)


class RankingsCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @property
    def guild_id(self) -> int:
        return self.bot.config.guild_id  # type: ignore[attr-defined]

    async def cog_load(self) -> None:
        self.bot.add_view(MyPositionView())
        self.ticker.start()

    async def cog_unload(self) -> None:
        self.ticker.cancel()

    @tasks.loop(hours=1)
    async def ticker(self) -> None:
        try:
            await self.refresh_boards()
        except Exception:
            logger.exception("Rankings: hourly refresh failed")

    @ticker.before_loop
    async def before_ticker(self) -> None:
        await self.bot.wait_until_ready()

    async def _entries(self, guild: discord.Guild, rows: list[tuple[int, str]]) -> list[PodiumEntry]:
        out = []
        looks = await shop_service.looks(guild.id, [user_id for user_id, _ in rows])
        for user_id, value in rows:
            member = guild.get_member(user_id)
            if member is None:
                continue
            look = looks.get(user_id)
            out.append(
                PodiumEntry(
                    faces.drawable_name(member.display_name, member.name),
                    name_color(member),
                    value,
                    await LevelsCog._avatar(member),
                    frame=look.frame if look else None,
                    title=look.title if look else None,
                )
            )
        return out

    def _text_embed(
        self, guild: discord.Guild, global_rows: list, coin_rows: list, titles: dict[int, str] | None = None
    ) -> discord.Embed:
        titles = titles or {}

        def line(i: int, user_id: int, value: str) -> str:
            member = guild.get_member(user_id)
            name = discord.utils.escape_markdown(member.display_name) if member else "Ancien membre"
            title = f" · {discord.utils.escape_markdown(titles[user_id])}" if titles.get(user_id) else ""
            return f"`{i:>2}.` **{name}{title}** — {value}"

        embed = discord.Embed(title="🏆 Classements", color=discord.Color.gold())
        embed.add_field(
            name="Niveau global",
            value="\n".join(
                line(i, r["user_id"], f"niv. {rules.level_of(int(r['xp']))}") for i, r in enumerate(global_rows, 1)
            )
            or "Personne pour l'instant",
            inline=False,
        )
        embed.add_field(
            name=CURRENCY_NAME,
            value="\n".join(
                line(i, r["user_id"], f"{_fmt(int(r['balance']))} {CURRENCY_EMOJI}") for i, r in enumerate(coin_rows, 1)
            )
            or "Personne pour l'instant",
            inline=False,
        )
        embed.set_footer(text=FOOTER)
        return embed

    async def activate(self, guild_id: int) -> None:
        """At the season launch: publish the boards set up in advance, then stop the old ones."""
        if not await get_pool().fetchval("SELECT 1 FROM rankings_config WHERE guild_id = $1", guild_id):
            return
        await self.refresh_boards(guild_id)
        await retire_old_boards(guild_id)

    async def refresh_boards(self, guild_id: int | None = None) -> None:
        guild_id = guild_id or self.guild_id
        pool = get_pool()
        cfg = await pool.fetchrow("SELECT * FROM rankings_config WHERE guild_id = $1", guild_id)
        guild = self.bot.get_guild(guild_id)
        if cfg is None or guild is None:
            return
        channel = guild.get_channel(cfg["channel_id"])
        if channel is None:
            return
        season = await service.active_season(guild_id)
        if season is None:
            return  # published when the first season opens (LevelsCog.after_launch)
        kicker = f"Saison {season['number']}"

        top = await service.top_season(guild_id, 5)
        xp_entries = await self._entries(
            guild, [(r["user_id"], f"niv. {rules.level_of(int(r['xp']))} · {_fmt(int(r['xp']))} XP") for r in top]
        )
        afk = guild.afk_channel.id if guild.afk_channel else None
        voice_entries = await self._entries(
            guild, [(r["user_id"], _hours(float(r["seconds"]))) for r in await voice_week(guild_id, afk)]
        )
        xp_png = await asyncio.to_thread(render_podium, kicker, "Niveaux de saison", xp_entries, FOOTER)
        voice_png = await asyncio.to_thread(render_podium, "7 derniers jours", "Vocal", voice_entries, FOOTER)
        global_rows, coin_rows = await service.top_global(guild_id, 10), await coins_top(guild_id)
        looks = await shop_service.looks(guild_id, [r["user_id"] for r in [*global_rows, *coin_rows]])
        titles = {user_id: look.title for user_id, look in looks.items() if look.title}
        embed = self._text_embed(guild, global_rows, coin_rows, titles)

        ids = {
            "xp_message_id": await publish(
                channel, cfg["xp_message_id"], file=discord.File(io.BytesIO(xp_png), filename="niveaux.png")
            ),
            "voice_message_id": await publish(
                channel, cfg["voice_message_id"], file=discord.File(io.BytesIO(voice_png), filename="vocal.png")
            ),
            "text_message_id": await publish(channel, cfg["text_message_id"], embed=embed, view=MyPositionView()),
        }
        if any(ids[k] != cfg[k] for k in ids):
            await pool.execute(
                "UPDATE rankings_config SET xp_message_id = $2, voice_message_id = $3, text_message_id = $4 "
                "WHERE guild_id = $1",
                guild_id,
                ids["xp_message_id"],
                ids["voice_message_id"],
                ids["text_message_id"],
            )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(RankingsCog(bot))

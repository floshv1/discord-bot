from __future__ import annotations

import asyncio
import calendar
import datetime
import io
from datetime import date
from zoneinfo import ZoneInfo

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks
from loguru import logger

from bot.cogs.birthday import card
from bot.cogs.currency import service as currency_service
from bot.cogs.currency.leaderboard import mark_dirty as mark_coins_dirty
from bot.cogs.levels import service as levels_service
from bot.cogs.shop import faces
from bot.db.client import get_pool

PARIS_TZ = ZoneInfo("Europe/Paris")
MIN_YEAR = 1900


def _in_year(year: int, month: int, day: int) -> date:
    """The birthday as it falls in ``year``, clamped to the last day of the month.

    Feb 29 lands on Feb 28 in a non-leap year: a birthday that shifts by a day beats
    one that disappears for three years.
    """
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day, last_day))


def _next_occurrence(day: int, month: int, today: date) -> date:
    this_year = _in_year(today.year, month, day)
    if this_year >= today:
        return this_year
    return _in_year(today.year + 1, month, day)


async def claim_wishes_day(guild_id: int, today: date) -> bool:
    """Claim today's birthday announcement. True for exactly one caller, once per day.

    The wishes used to fire only inside the exact 00:00 minute, so a bot that was down or
    slow across midnight skipped the day entirely — and one that restarted *during* that
    minute could wish twice. Claiming the day in a single atomic statement makes the send
    idempotent, and lets a bot that comes up late still catch the day up.

    The very first claim for a guild only *seeds* the row and returns False: a bot being
    installed (or this table being migrated in) at 3pm should not immediately blast wishes
    at the channel. Announcements start from the next midnight.
    """
    pool = get_pool()
    row = await pool.fetchrow(
        """
        INSERT INTO birthday_announcements (guild_id, last_wishes_on)
        VALUES ($1, $2)
        ON CONFLICT (guild_id) DO UPDATE SET last_wishes_on = EXCLUDED.last_wishes_on
          WHERE birthday_announcements.last_wishes_on < EXCLUDED.last_wishes_on
        RETURNING (xmax = 0) AS inserted
        """,
        guild_id,
        today,
    )
    if row is None:
        return False  # already announced today
    return not row["inserted"]  # a fresh row is a seed, not a day we owe wishes for


def _days_label(delta: int) -> str:
    if delta < 0:
        return "passé"
    return {0: "aujourd'hui 🎂", 1: "demain"}.get(delta, f"dans {delta} jours")


def wished_days(today: date) -> list[int]:
    """The registered days wished on `today`: the last day of a month also takes the days that month does
    not have, so February 29 is wished on the 28th in a common year (same rule as `_in_year`)."""
    last_day = calendar.monthrange(today.year, today.month)[1]
    return list(range(today.day, 32)) if today.day == last_day else [today.day]


BIRTHDAY_GIFT = 500
MAX_CARDS = 10  # files in one Discord message


async def pay_birthday(guild_id: int, user_id: int, year: int) -> bool:
    """The birthday gift, once a year and only while a levels season is open."""
    if await levels_service.active_season(guild_id) is None:
        return False
    reason = f"birthday:{year}"
    async with get_pool().acquire() as conn:
        async with conn.transaction():
            await currency_service.get_balance_locked(conn, guild_id=guild_id, user_id=user_id)
            if await levels_service.already_paid(conn, user_id, reason):
                return False
            await currency_service.adjust(conn, guild_id=guild_id, user_id=user_id, amount=BIRTHDAY_GIFT, reason=reason)
    return True


class BirthdayCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        self.birthday_ticker.start()

    async def cog_unload(self) -> None:
        self.birthday_ticker.cancel()

    @tasks.loop(minutes=1)
    async def birthday_ticker(self) -> None:
        now = datetime.datetime.now(PARIS_TZ)
        guild_id = self.bot.config.guild_id  # type: ignore[attr-defined]
        # Whoever claims the day sends the wishes. Normally that's the 00:00 tick; if the
        # bot was down at midnight, it's the first tick after it comes back, so the day
        # isn't lost. Either way it happens once.
        if not await claim_wishes_day(guild_id, now.date()):
            return
        await self._update_upcoming_embed()
        await self._update_month_embed()
        await self._send_birthday_wishes(now)

    @birthday_ticker.before_loop
    async def before_birthday_ticker(self) -> None:
        await self.bot.wait_until_ready()
        await self._update_upcoming_embed()
        await self._update_month_embed()

    @birthday_ticker.error
    async def birthday_ticker_error(self, error: BaseException) -> None:
        logger.warning(f"birthday_ticker error (will retry next tick): {error}")

    async def _update_upcoming_embed(self) -> None:
        config = self.bot.config  # type: ignore[attr-defined]
        pool = get_pool()
        guild_id = config.guild_id

        # The channel lives in the DB, set by /setup birthday — no row means it wasn't run.
        cfg = await pool.fetchrow(
            "SELECT channel_id, upcoming_message_id FROM birthday_config WHERE guild_id = $1",
            guild_id,
        )
        if not cfg or not cfg["upcoming_message_id"]:
            return

        rows = await pool.fetch(
            "SELECT user_id, username, day, month, year FROM birthdays WHERE guild_id = $1",
            guild_id,
        )

        today = datetime.datetime.now(PARIS_TZ).date()
        items = []
        for r in rows:
            next_bd = _next_occurrence(r["day"], r["month"], today)
            delta = (next_bd - today).days
            age = next_bd.year - r["year"]
            items.append((delta, r, age))
        items.sort(key=lambda x: x[0])

        embed = discord.Embed(title="🎉 Prochains anniversaires", color=discord.Color.blue())
        if not items:
            embed.description = "Aucun anniversaire enregistré. Ajoute le tien avec `/birthday set`."
        else:
            for delta, r, age in items:
                embed.add_field(
                    name=r["username"],
                    value=f"{r['day']:02d}/{r['month']:02d} ({card.years(age)}) · {_days_label(delta)}",
                    inline=False,
                )

        guild = self.bot.get_guild(guild_id)
        if not guild:
            return
        channel = guild.get_channel(cfg["channel_id"])
        if not channel:
            return
        try:
            msg = await channel.fetch_message(cfg["upcoming_message_id"])
            await msg.edit(embed=embed)
        except discord.NotFound:
            logger.warning("Birthday upcoming message not found.")

    async def _update_month_embed(self) -> None:
        config = self.bot.config  # type: ignore[attr-defined]
        pool = get_pool()
        guild_id = config.guild_id

        cfg = await pool.fetchrow(
            "SELECT channel_id, month_message_id FROM birthday_config WHERE guild_id = $1",
            guild_id,
        )
        if not cfg or not cfg["month_message_id"]:
            return

        now = datetime.datetime.now(PARIS_TZ)
        today = now.date()
        month = now.month

        rows = await pool.fetch(
            "SELECT user_id, username, day, month, year FROM birthdays WHERE guild_id = $1 AND month = $2 ORDER BY day",
            guild_id,
            month,
        )

        embed = discord.Embed(
            title="📅 Anniversaires du mois",
            color=discord.Color.purple(),
        )
        if not rows:
            embed.description = "Aucun anniversaire ce mois-ci."
        else:
            for r in rows:
                delta = (_in_year(today.year, r["month"], r["day"]) - today).days  # negative once past
                age = today.year - r["year"]
                embed.add_field(
                    name=r["username"],
                    value=f"{r['day']:02d}/{r['month']:02d} ({card.years(age)}) · {_days_label(delta)}",
                    inline=False,
                )

        guild = self.bot.get_guild(guild_id)
        if not guild:
            return
        channel = guild.get_channel(cfg["channel_id"])
        if not channel:
            return
        try:
            msg = await channel.fetch_message(cfg["month_message_id"])
            await msg.edit(embed=embed)
        except discord.NotFound:
            logger.warning("Birthday month message not found.")

    async def _send_birthday_wishes(self, now: datetime.datetime) -> None:
        config = self.bot.config  # type: ignore[attr-defined]
        pool = get_pool()
        guild_id = config.guild_id

        cfg = await pool.fetchrow(
            "SELECT channel_id, announce_channel_id FROM birthday_config WHERE guild_id = $1",
            guild_id,
        )
        if not cfg:
            return
        # Falls back to the embeds channel when /setup birthday wasn't given a separate one.
        announce_channel_id = cfg["announce_channel_id"] or cfg["channel_id"]

        rows = await pool.fetch(
            "SELECT user_id, year FROM birthdays WHERE guild_id = $1 AND day = ANY($2::INT[]) AND month = $3",
            guild_id,
            wished_days(now.date()),
            now.month,
        )
        if not rows:
            return

        guild = self.bot.get_guild(guild_id)
        if not guild:
            return
        channel = guild.get_channel(announce_channel_id)
        if not channel:
            return

        gifted = set()
        for r in rows:
            try:
                if await pay_birthday(guild_id, r["user_id"], now.year):
                    gifted.add(r["user_id"])
            except Exception:
                logger.exception(f"Birthday: could not pay the gift of {r['user_id']}")
        if gifted:
            mark_coins_dirty(self.bot)
        wishes = "\n".join(
            f"- <@{r['user_id']}> fête ses {card.years(now.year - r['year'])} 🎈"
            + (f" · +{BIRTHDAY_GIFT} pièces" if r["user_id"] in gifted else "")
            for r in rows
        )
        text = f"🎂 Joyeux anniversaire à :\n{wishes}"
        mentions = discord.AllowedMentions(
            everyone=False, roles=False, users=[discord.Object(id=r["user_id"]) for r in rows]
        )
        files = await self._cards(guild, rows, gifted, now.year)
        try:
            await channel.send(text, files=files, allowed_mentions=mentions)
        except (discord.HTTPException, aiohttp.ClientError, TimeoutError) as err:
            if not files:
                raise
            # The day is already claimed: without a second try as text, the wishes would be lost.
            logger.warning(f"Birthday: cards not sent ({type(err).__name__}), sending the wishes as text")
            await channel.send(text, allowed_mentions=mentions)

    async def _cards(self, guild: discord.Guild, rows, gifted: set[int], year: int) -> list[discord.File]:
        """One card per member still here, up to Discord's ten files. Never raises: the text goes out alone."""
        looks = await faces.member_looks(guild, [r["user_id"] for r in rows], avatar_size=512)
        files: list[discord.File] = []
        for r in rows:
            look = looks.get(r["user_id"])
            if look is None or len(files) == MAX_CARDS:
                continue
            gift = BIRTHDAY_GIFT if r["user_id"] in gifted else None
            try:
                png = await asyncio.to_thread(card.render_birthday, look, year - r["year"], gift)
            except Exception:
                logger.exception(f"Birthday: could not draw the card of {r['user_id']}")
                continue
            files.append(discord.File(io.BytesIO(png), filename=f"anniversaire-{len(files) + 1}.png"))
        return files

    birthday = app_commands.Group(name="birthday", description="Les anniversaires du serveur.")

    @birthday.command(name="set", description="Enregistre ta date d'anniversaire.")
    @app_commands.describe(day="Jour (1 à 31)", month="Mois (1 à 12)", year="Année de naissance (ex. 2002)")
    async def birthday_set(self, interaction: discord.Interaction, day: int, month: int, year: int) -> None:
        if not MIN_YEAR <= year <= datetime.datetime.now(PARIS_TZ).year:
            await interaction.response.send_message(f"❌ {year} : vérifie l'année de naissance.", ephemeral=True)
            return
        try:
            date(year, month, day)
        except ValueError:
            await interaction.response.send_message(
                f"❌ Le {day:02d}/{month:02d}/{year} n'existe pas : vérifie le jour et le mois.", ephemeral=True
            )
            return

        pool = get_pool()
        await pool.execute(
            """
            INSERT INTO birthdays (user_id, guild_id, username, day, month, year)
            VALUES ($1, $2, $3, $4, $5, $6)
            -- guild_id is re-stamped like the rest: the row is keyed on user_id alone, but
            -- every read filters on the guild (see _update_upcoming_embed). Without it, a
            -- member whose birthday was registered on a server the bot has since left stays
            -- invisible in the embeds *even after re-running this command* — the upsert
            -- would update the date and leave the stale guild in place.
            ON CONFLICT (user_id) DO UPDATE
              SET guild_id = EXCLUDED.guild_id,
                  username = EXCLUDED.username,
                  day = EXCLUDED.day,
                  month = EXCLUDED.month,
                  year = EXCLUDED.year,
                  updated_at = NOW()
            """,
            interaction.user.id,
            interaction.guild_id,
            interaction.user.name,
            day,
            month,
            year,
        )

        await interaction.response.send_message(
            f"🎉 Anniversaire enregistré : {day:02d}/{month:02d}/{year}.", ephemeral=True
        )
        await self._update_upcoming_embed()
        await self._update_month_embed()

    @birthday.command(name="delete", description="Supprime ta date d'anniversaire.")
    async def birthday_delete(self, interaction: discord.Interaction) -> None:
        pool = get_pool()
        result = await pool.execute(
            "DELETE FROM birthdays WHERE user_id = $1 AND guild_id = $2",
            interaction.user.id,
            interaction.guild_id,
        )
        if result == "DELETE 0":
            await interaction.response.send_message("Tu n'as pas d'anniversaire enregistré.", ephemeral=True)
            return

        await interaction.response.send_message("✅ Anniversaire supprimé.", ephemeral=True)
        await self._update_upcoming_embed()
        await self._update_month_embed()

    @birthday.command(name="list", description="Les prochains anniversaires.")
    async def birthday_list(self, interaction: discord.Interaction) -> None:
        pool = get_pool()
        rows = await pool.fetch(
            "SELECT user_id, username, day, month, year FROM birthdays WHERE guild_id = $1",
            interaction.guild_id,
        )

        today = datetime.datetime.now(PARIS_TZ).date()
        items = []
        for r in rows:
            next_bd = _next_occurrence(r["day"], r["month"], today)
            delta = (next_bd - today).days
            age = next_bd.year - r["year"]
            items.append((delta, r, age))
        items.sort(key=lambda x: x[0])

        embed = discord.Embed(title="🎉 Prochains anniversaires", color=discord.Color.blue())
        if not items:
            embed.description = "Aucun anniversaire enregistré. Ajoute le tien avec `/birthday set`."
        else:
            for delta, r, age in items:
                embed.add_field(
                    name=r["username"],
                    value=f"{r['day']:02d}/{r['month']:02d} ({card.years(age)}) · {_days_label(delta)}",
                    inline=False,
                )

        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(BirthdayCog(bot))

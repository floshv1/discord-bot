from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands
from loguru import logger

from bot.cogs.announce import service as announce_service
from bot.cogs.betting import placement
from bot.cogs.betting import service as betting_service
from bot.cogs.betting.cog import BettingCog
from bot.cogs.birthday.cog import BirthdayCog
from bot.cogs.currency import service as currency_service
from bot.cogs.currency.cog import CurrencyCog
from bot.cogs.currency.embeds import build_panel_embed as build_currency_panel_embed
from bot.cogs.currency.views import CurrencyPanelView
from bot.cogs.customs import service as customs_service
from bot.cogs.levels import service as levels_service
from bot.cogs.levels import setup as levels_setup
from bot.cogs.loldle import service as loldle_service
from bot.cogs.loldle.views import PlayView
from bot.cogs.music import service as music_service
from bot.cogs.music.cog import MusicCog
from bot.cogs.music.embeds import build_history_embed, build_idle_embed
from bot.cogs.music.views import NowPlayingView
from bot.cogs.rankings import cog as rankings
from bot.cogs.shop import requests as shop_requests
from bot.cogs.shop import roles as shop_roles
from bot.cogs.voice.cog import VoiceCog
from bot.core.discord_utils import pin
from bot.db.client import get_pool


async def delete_setup_messages(
    client: discord.Client,
    channel_id: int | None,
    message_ids: list[int | None],
) -> int:
    """Delete the messages a previous /setup run posted. Returns how many went away.

    Without this, re-running /setup orphans the old panel: its buttons keep working (the
    views are persistent by custom_id), while the leaderboard beside it silently stops
    updating, because the DB now points at the new message. Best-effort — an admin who
    already cleared the channel by hand must not break setup.
    """
    if channel_id is None:
        return 0
    channel = client.get_channel(channel_id)
    if channel is None:
        return 0

    deleted = 0
    for message_id in message_ids:
        if message_id is None:
            continue
        try:
            message = await channel.fetch_message(message_id)
            await message.delete()
            deleted += 1
        except (discord.NotFound, discord.Forbidden):
            continue
        except discord.HTTPException as exc:
            logger.warning(f"Could not delete old setup message {message_id}: {exc}")
    return deleted


def status_line(name: str, command: str, channel_mention: str | None, missing_messages: int) -> str:
    """One line of /setup status.

    The middle case is the one an admin currently has no way to see: the config row exists,
    so the feature looks set up, but its message was deleted and it has silently stopped
    updating ever since.
    """
    if channel_mention is None:
        return f"❌ **{name}** — not set up. Run `{command}`."
    if missing_messages:
        return f"⚠️ **{name}** — {channel_mention}, but {missing_messages} message(s) are gone. Re-run `{command}`."
    return f"✅ **{name}** — {channel_mention}"


# name, table, message-id columns, the command that (re)creates it
FEATURES: list[tuple[str, str, list[str], str]] = [
    ("Voice leaderboard", "voice_leaderboard", ["weekly_message_id", "alltime_message_id"], "/setup voice"),
    ("Birthdays", "birthday_config", ["upcoming_message_id", "month_message_id"], "/setup birthday"),
    ("Currency", "currency_leaderboard", ["message_id", "panel_message_id", "pnl_message_id"], "/setup currency"),
    ("Music", "music_config", ["now_playing_message_id", "history_message_id"], "/setup music"),
    ("Customs", "customs_config", [], "/setup customs"),
    ("LoLdle", "loldle_config", ["board_message_id"], "/setup loldle"),
    ("Betting", "betting_config", [], "/setup betting"),
    ("Announcements", "announce_config", [], "/setup announce"),
    ("Reprimand", "reprimand_config", [], "/setup reprimand"),
    ("Levels", "levels_config", [], "/setup niveaux"),
    ("Shop", "shop_config", ["showcase_message_id"], "/setup boutique"),
    ("Rankings", "rankings_config", [], "/setup classements"),  # its boards only exist once a season runs
]
# Tables whose main channel is not called `channel_id`.
CHANNEL_COLUMNS = {"levels_config": "announce_channel_id", "shop_config": "showcase_channel_id"}


async def _count_missing(client: discord.Client, channel_id: int, message_ids: list[int | None]) -> int:
    channel = client.get_channel(channel_id)
    if channel is None:
        return len([m for m in message_ids if m is not None])

    missing = 0
    for message_id in message_ids:
        if message_id is None:
            missing += 1
            continue
        try:
            await channel.fetch_message(message_id)
        except (discord.NotFound, discord.Forbidden):
            missing += 1
        except discord.HTTPException:
            pass  # transient — don't cry wolf
    return missing


async def _clear_previous(client: discord.Client, guild_id: int, table: str, columns: list[str]) -> None:
    """Look up what the last /setup wrote into ``table`` and delete those messages."""
    pool = get_pool()
    row = await pool.fetchrow(
        f"SELECT channel_id, {', '.join(columns)} FROM {table} WHERE guild_id = $1",  # noqa: S608 - names are literals
        guild_id,
    )
    if row:
        await delete_setup_messages(client, row["channel_id"], [row[c] for c in columns])


class SetupCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    setup = app_commands.Group(name="setup", description="Initialize bot features (moderators).")

    @setup.command(name="status", description="Show which features are configured, and which need attention.")
    @app_commands.default_permissions(manage_guild=True)
    async def setup_status(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        pool = get_pool()

        lines = []
        for name, table, columns, command in FEATURES:
            selected = ", ".join([f"{CHANNEL_COLUMNS.get(table, 'channel_id')} AS channel_id", *columns])
            row = await pool.fetchrow(
                f"SELECT {selected} FROM {table} WHERE guild_id = $1",  # noqa: S608 - names are literals
                interaction.guild_id,
            )
            if row is None or row["channel_id"] is None:
                lines.append(status_line(name, command, None, 0))
                continue
            channel = self.bot.get_channel(row["channel_id"])
            mention = channel.mention if channel else f"`#deleted-channel ({row['channel_id']})`"
            missing = await _count_missing(self.bot, row["channel_id"], [row[c] for c in columns])
            lines.append(status_line(name, command, mention, missing))

        embed = discord.Embed(
            title="🛠️ Setup status",
            description="\n".join(lines),
            color=discord.Color.blurple(),
        )
        await interaction.followup.send(embed=embed, ephemeral=True)

    @setup.command(name="voice", description="Post the voice leaderboards (weekly + all-time) in a channel.")
    @app_commands.describe(channel="Channel that will host the two pinned leaderboards")
    @app_commands.default_permissions(manage_guild=True)
    async def setup_voice(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        await interaction.response.defer(ephemeral=True)
        await _clear_previous(
            self.bot, interaction.guild_id, "voice_leaderboard", ["weekly_message_id", "alltime_message_id"]
        )
        weekly_msg = await channel.send(
            embed=discord.Embed(title="🎙️ Voice — Last 7 Days", description="Loading...", color=discord.Color.blurple())
        )
        await pin(weekly_msg)
        alltime_msg = await channel.send(
            embed=discord.Embed(title="🏆 Voice — All Time", description="Loading...", color=discord.Color.gold())
        )
        await pin(alltime_msg)
        pool = get_pool()
        await pool.execute(
            """
            INSERT INTO voice_leaderboard (guild_id, channel_id, weekly_message_id, alltime_message_id)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (guild_id) DO UPDATE
              SET channel_id = EXCLUDED.channel_id,
                  weekly_message_id = EXCLUDED.weekly_message_id,
                  alltime_message_id = EXCLUDED.alltime_message_id
            """,
            interaction.guild_id,
            channel.id,
            weekly_msg.id,
            alltime_msg.id,
        )
        cog: VoiceCog | None = self.bot.cogs.get("VoiceCog")  # type: ignore[assignment]
        if cog:
            await cog._update_weekly_message()
            await cog._update_alltime_message()
        await interaction.followup.send(f"✅ Voice leaderboards posted in {channel.mention}.", ephemeral=True)

    @setup.command(name="birthday", description="Post the birthday embeds (upcoming + this month) in a channel.")
    @app_commands.describe(
        channel="Channel that will host the two pinned birthday embeds",
        announce_channel="Where to send the midnight birthday wishes (defaults to the same channel)",
    )
    @app_commands.default_permissions(manage_guild=True)
    async def setup_birthday(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        announce_channel: discord.TextChannel | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        await _clear_previous(
            self.bot, interaction.guild_id, "birthday_config", ["upcoming_message_id", "month_message_id"]
        )
        upcoming_msg = await channel.send(
            embed=discord.Embed(
                title="🎉 Prochains anniversaires", description="Chargement…", color=discord.Color.blue()
            )
        )
        await pin(upcoming_msg)
        month_msg = await channel.send(
            embed=discord.Embed(
                title="📅 Anniversaires du mois",
                description="Chargement…",
                color=discord.Color.purple(),
            )
        )
        await pin(month_msg)
        pool = get_pool()
        await pool.execute(
            """
            INSERT INTO birthday_config
                (guild_id, channel_id, upcoming_message_id, month_message_id, announce_channel_id)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (guild_id) DO UPDATE
              SET channel_id = EXCLUDED.channel_id,
                  upcoming_message_id = EXCLUDED.upcoming_message_id,
                  month_message_id = EXCLUDED.month_message_id,
                  announce_channel_id = EXCLUDED.announce_channel_id
            """,
            interaction.guild_id,
            channel.id,
            upcoming_msg.id,
            month_msg.id,
            (announce_channel or channel).id,
        )
        cog: BirthdayCog | None = self.bot.cogs.get("BirthdayCog")  # type: ignore[assignment]
        if cog:
            await cog._update_upcoming_embed()
            await cog._update_month_embed()
        await interaction.followup.send(
            f"✅ Birthday embeds posted in {channel.mention}. "
            f"Wishes will go to {(announce_channel or channel).mention}.",
            ephemeral=True,
        )

    @setup.command(name="announce", description="Choisir le salon où /announce publie les annonces.")
    @app_commands.describe(channel="Salon qui recevra les annonces")
    @app_commands.default_permissions(manage_guild=True)
    async def setup_announce(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        # No message is posted here, so there is nothing to clear or pin — just the channel.
        await announce_service.set_announce_channel(interaction.guild_id, channel.id)
        await interaction.response.send_message(
            f"✅ Les annonces seront publiées dans {channel.mention}. Utilise `/announce` pour en écrire une.",
            ephemeral=True,
        )

    @setup.command(name="reprimand", description="Configure the Ennemi Public role and the goulag channel.")
    @app_commands.describe(
        role="Role applied to reprimanded members",
        channel="Channel they're restricted to",
    )
    @app_commands.default_permissions(manage_guild=True)
    async def setup_reprimand(
        self,
        interaction: discord.Interaction,
        role: discord.Role,
        channel: discord.TextChannel,
    ) -> None:
        pool = get_pool()
        await pool.execute(
            """
            INSERT INTO reprimand_config (guild_id, role_id, channel_id)
            VALUES ($1, $2, $3)
            ON CONFLICT (guild_id) DO UPDATE SET role_id = $2, channel_id = $3
            """,
            interaction.guild_id,
            role.id,
            channel.id,
        )
        await interaction.response.send_message(
            f"✅ Réprimande configurée : rôle {role.mention}, salon {channel.mention}.", ephemeral=True
        )

    @setup.command(name="currency", description="Post the FloshCoins panel + leaderboard, and fund every member.")
    @app_commands.describe(channel="Channel that will host the panel and pinned leaderboard")
    @app_commands.default_permissions(manage_guild=True)
    async def setup_currency(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        await interaction.response.defer(ephemeral=True)
        await _clear_previous(
            self.bot,
            interaction.guild_id,
            "currency_leaderboard",
            ["message_id", "panel_message_id", "pnl_message_id"],
        )

        # Give every current member their starting balance so the leaderboard isn't empty on day one.
        # Safe to re-run: backfill_wallets only creates wallets that don't exist yet, so nobody's
        # balance is reset by a second /setup currency.
        member_ids = [m.id for m in interaction.guild.members if not m.bot]
        funded = await currency_service.backfill_wallets(interaction.guild_id, member_ids)

        panel_view = CurrencyPanelView()
        panel_message = await channel.send(
            embed=build_currency_panel_embed(await levels_service.active_season(interaction.guild_id) is not None),
            view=panel_view,
        )
        await pin(panel_message)
        self.bot.add_view(panel_view)
        leaderboard_message = await channel.send(
            embed=discord.Embed(title="🪙 FloshCoins Leaderboard", description="Loading...", color=discord.Color.gold())
        )
        await pin(leaderboard_message)
        pnl_message = await channel.send(
            embed=discord.Embed(title="📈 Bénéfices & pertes", description="Loading...", color=discord.Color.green())
        )
        await pin(pnl_message)
        pool = get_pool()
        await pool.execute(
            """
            INSERT INTO currency_leaderboard (guild_id, channel_id, message_id, panel_message_id, pnl_message_id)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (guild_id) DO UPDATE
              SET channel_id = EXCLUDED.channel_id,
                  message_id = EXCLUDED.message_id,
                  panel_message_id = EXCLUDED.panel_message_id,
                  pnl_message_id = EXCLUDED.pnl_message_id
            """,
            interaction.guild_id,
            channel.id,
            leaderboard_message.id,
            panel_message.id,
            pnl_message.id,
        )
        cog: CurrencyCog | None = self.bot.cogs.get("CurrencyCog")  # type: ignore[assignment]
        if cog:
            await cog._update_leaderboard_message()
            await cog._update_pnl_message()
        await interaction.followup.send(
            f"✅ Panneau + classement + bénéfices/pertes postés dans {channel.mention}. "
            f"**{funded}** nouveau(x) portefeuille(s) créé(s).",
            ephemeral=True,
        )

    @setup.command(name="betting", description="Set the channel where betting cards are posted.")
    @app_commands.describe(
        channel="Salon des paris : un forum (un post par match, tags) ou un salon texte (fallback des catégories)",
        staff_channel="Private channel where settlement recaps are posted (optional)",
        foot="Channel for football cards — World Cup, Euro (optional, text mode only)",
        lec="Channel for European LoL cards — LEC (optional)",
        inter="Channel for international LoL cards — Worlds, MSI, EWC (optional)",
        perso="Channel for community bets made with /bet create (optional)",
    )
    @app_commands.default_permissions(manage_guild=True)
    async def setup_betting(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | discord.ForumChannel,
        staff_channel: discord.TextChannel | None = None,
        foot: discord.TextChannel | None = None,
        lec: discord.TextChannel | None = None,
        inter: discord.TextChannel | None = None,
        perso: discord.TextChannel | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        cog: BettingCog | None = self.bot.cogs.get("BettingCog")  # type: ignore[assignment]
        await betting_service.set_betting_channel(
            interaction.guild_id, channel.id, staff_channel.id if staff_channel else None
        )
        # A new channel gets its own « Programme » post; the old forum's one is left behind.
        await betting_service.set_forum_board(interaction.guild_id, None)

        # Drop the boards the last run pinned, before the rows that point at them are replaced.
        # Otherwise a re-route leaves a stale board pinned in a channel that no longer receives
        # those cards, still listing fixtures it will never be updated with again.
        for old in (await betting_service.get_category_channels(interaction.guild_id)).values():
            await delete_setup_messages(self.bot, old["channel_id"], [old["board_message_id"]])

        # A category left out of a re-run is one the admin dropped: set_category_channels
        # replaces the lot, so its cards fall back to `channel` rather than keep landing in a
        # channel nobody asked for any more. Same rule as staff_channel.
        routed = {
            betting_service.CATEGORY_FOOT: foot,
            betting_service.CATEGORY_LEC: lec,
            betting_service.CATEGORY_INTER: inter,
            betting_service.CATEGORY_CUSTOM: perso,
        }
        if placement.is_forum(channel):
            await self._setup_betting_forum(interaction, channel, staff_channel, ignored=any(routed.values()))
            return
        await betting_service.set_category_channels(
            interaction.guild_id, {cat: ch.id for cat, ch in routed.items() if ch is not None}
        )
        stats = await cog.poll_fixtures_now() if cog else {}

        # Report per provider so a dead feed is obvious, and so "already posted" doesn't
        # read as "broken" — both would otherwise show up as zero new markets.
        lines = [f"• `{name}` — {stat.summary()}" for name, stat in stats.items()]
        detail = (
            "\n".join(lines)
            if lines
            else "_Aucun provider configuré — seuls les paris communautaires (`/bet create`) apparaîtront ici._"
        )
        staff_line = (
            f"\n📋 Récaps de résolution dans {staff_channel.mention}."
            if staff_channel
            else "\n📋 Aucun salon staff : les parieurs recevront leurs MP, mais aucun récap ne sera posté."
        )
        routed_line = (
            "\n🗂️ "
            + " · ".join(
                f"{betting_service.CATEGORY_LABELS[cat]} → {ch.mention}" for cat, ch in routed.items() if ch is not None
            )
            if any(routed.values())
            else f"\n🗂️ Aucun salon par catégorie : tout atterrit dans {channel.mention}."
        )
        await interaction.followup.send(
            f"✅ Salon de paris : {channel.mention}.{staff_line}{routed_line}\n\n{detail}",
            ephemeral=True,
        )

    async def _setup_betting_forum(
        self,
        interaction: discord.Interaction,
        forum: discord.ForumChannel,
        staff_channel: discord.TextChannel | None,
        *,
        ignored: bool,
    ) -> None:
        """Forum mode: every market is a post, tagged by category; per-category channels are dropped."""
        await betting_service.set_category_channels(interaction.guild_id, {})
        lines = [f"✅ Salon de paris : {forum.mention} (forum : un post par match, tag par catégorie)."]
        missing = placement.missing_permissions(forum, forum.guild.me)
        if missing:
            lines.append("⚠️ Il me manque sur ce forum : " + ", ".join(missing) + ".")
        else:
            created = await placement.ensure_tags(forum)
            if created:
                lines.append("🏷️ Tags créés : " + ", ".join(created) + ".")
        if ignored:
            lines.append("ℹ️ Salons par catégorie ignorés : en mode forum, les tags les remplacent.")
        lines.append(
            f"📋 Récaps de résolution dans {staff_channel.mention}."
            if staff_channel
            else "📋 Aucun salon staff : les parieurs recevront leurs MP, mais aucun récap ne sera posté."
        )
        cog: BettingCog | None = self.bot.cogs.get("BettingCog")  # type: ignore[assignment]
        if cog and not missing:
            stats = await cog.poll_fixtures_now()
            lines += [f"• `{name}` — {stat.summary()}" for name, stat in stats.items()]
        await interaction.followup.send("\n".join(lines), ephemeral=True)

    @setup.command(name="music", description="Post the pinned Now-Playing card and play history in a channel.")
    @app_commands.describe(channel="Channel that will host the two pinned music cards, and all music output")
    @app_commands.default_permissions(manage_guild=True)
    async def setup_music(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        await interaction.response.defer(ephemeral=True)
        await _clear_previous(
            self.bot, interaction.guild_id, "music_config", ["now_playing_message_id", "history_message_id"]
        )

        # History first, Now Playing second: new messages land at the bottom, so the card
        # that actually changes stays the one nearest the conversation.
        history_message = await channel.send(embed=build_history_embed([]))
        await pin(history_message)
        now_playing_message = await channel.send(embed=build_idle_embed(), view=NowPlayingView(idle=True))
        await pin(now_playing_message)

        await music_service.set_config(interaction.guild_id, channel.id, now_playing_message.id, history_message.id)
        cog: MusicCog | None = self.bot.cogs.get("MusicCog")  # type: ignore[assignment]
        if cog:
            await cog.refresh_cards(interaction.guild_id)
        await interaction.followup.send(
            f"✅ Music cards posted in {channel.mention}. All music output — the Now-Playing card, "
            "the history, and why the bot left — now lands there, wherever `/play` is typed.",
            ephemeral=True,
        )

    @setup.command(name="customs", description="Choisir le salon des customs LoL et le rôle à pinger.")
    @app_commands.describe(channel="Salon où les inscriptions sont postées", role="Rôle pingé à chaque nouvelle custom")
    @app_commands.default_permissions(manage_guild=True)
    async def setup_customs(
        self, interaction: discord.Interaction, channel: discord.TextChannel, role: discord.Role | None = None
    ) -> None:
        # Config only: the cards belong to each custom, there is no pinned message to clear.
        await customs_service.set_config(interaction.guild_id, channel.id, role.id if role else None)
        lines = [
            f"✅ Les customs seront postées dans {channel.mention}"
            + (f", avec un ping {role.mention}." if role else ".")
        ]
        perms = channel.permissions_for(interaction.guild.me)
        if not (perms.create_private_threads and perms.send_messages_in_threads):
            lines.append(
                "⚠️ Donne-moi **Créer des fils privés** et **Envoyer des messages dans les fils** dans ce salon : "
                "sans ça, pas de fil réservé aux joueurs."
            )
        if not self.bot.config.lolamis_url:  # type: ignore[attr-defined]
            lines.append("⚠️ `LOLAMIS_URL` n'est pas défini : `/custom` répondra que la feature est désactivée.")
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @setup.command(name="loldle", description="Poster le classement LoLdle et choisir le salon des résultats.")
    @app_commands.describe(
        channel="Salon du classement épinglé, des grilles, du récap de minuit et du rappel de 9h",
    )
    @app_commands.default_permissions(manage_guild=True)
    async def setup_loldle(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        await interaction.response.defer(ephemeral=True)
        await _clear_previous(self.bot, interaction.guild_id, "loldle_config", ["board_message_id"])
        cog = self.bot.cogs.get("LoldleCog")
        if cog is None:
            await interaction.followup.send("Le LoLdle n'est pas chargé.", ephemeral=True)
            return
        message = await channel.send(
            embed=await cog.render_board(interaction.guild_id),  # type: ignore[attr-defined]
            view=PlayView(),
        )
        await pin(message)
        await loldle_service.set_config(interaction.guild_id, channel.id, message.id)
        await interaction.followup.send(
            f"✅ LoLdle prêt dans {channel.mention}. Récap à minuit, puis à 9h un rappel aux joueurs de la veille. "
            "Le premier récap partira à la prochaine minuit.",
            ephemeral=True,
        )

    @setup.command(name="niveaux", description="Configurer les niveaux : annonces, salons exclus, rôles de palier.")
    @app_commands.describe(
        salon="Salon où annoncer les montées de niveau",
        salons_exclus="Salons qui ne rapportent pas d'XP (mentions : #bot #spam)",
        prive="Annoncer en message privé plutôt que dans le salon",
    )
    @app_commands.default_permissions(manage_guild=True)
    async def setup_levels(
        self,
        interaction: discord.Interaction,
        salon: discord.TextChannel,
        salons_exclus: str | None = None,
        prive: bool = False,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        excluded = levels_setup.parse_channel_mentions(salons_exclus)
        try:
            role_ids, created = await levels_setup.ensure_tier_roles(guild)
        except discord.HTTPException as e:
            await interaction.followup.send(
                f"Impossible de créer les rôles de palier ({e.text or e.status}). "
                "Le bot a-t-il la permission **Gérer les rôles** ?",
                ephemeral=True,
            )
            return
        await levels_service.set_config(
            guild.id, announce_channel_id=salon.id, excluded_channel_ids=excluded, role_ids=role_ids, private=prive
        )
        cog = self.bot.cogs.get("LevelsCog")
        if cog is not None:
            await cog.refresh()  # type: ignore[attr-defined]
        lines = [f"✅ Niveaux configurés : annonces {'en message privé' if prive else 'dans ' + salon.mention}."]
        lines.append("Salons exclus : " + (", ".join(f"<#{c}>" for c in excluded) if excluded else "aucun"))
        lines.append(f"Rôles créés : {', '.join(created)}" if created else "Rôles de palier : déjà présents.")
        blocked = levels_setup.roles_out_of_reach(
            guild.me, [r for r in (guild.get_role(i) for i in role_ids.values()) if r is not None]
        )
        if blocked:
            lines.append(
                "⚠️ Monte le rôle du bot au-dessus de ces rôles, sinon il ne pourra pas les donner : "
                + ", ".join(blocked)
            )
        lines.append("L'XP ne compte qu'une fois la saison lancée (`/saison-admin lancer`).")
        await interaction.followup.send("\n".join(lines), ephemeral=True)

    @setup.command(name="boutique", description="Créer les rôles de couleur et publier la vitrine de la boutique.")
    @app_commands.describe(
        salon="Salon de la vitrine (image du catalogue et boutons), facultatif",
        staff="Salon où les modos valident les demandes (titre perso, rôle perso, mise en avant)",
        vitrine="Salon où le bot publie les mises en avant (seul le bot y écrit)",
    )
    @app_commands.default_permissions(manage_guild=True)
    async def setup_shop(
        self,
        interaction: discord.Interaction,
        salon: discord.TextChannel | None = None,
        staff: discord.TextChannel | None = None,
        vitrine: discord.TextChannel | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        try:
            custom = await shop_requests.custom_role_ids(guild.id)  # custom roles stay above the colours
            role_ids, created = await shop_roles.ensure_color_roles(guild, above=custom)
        except discord.HTTPException as e:
            await interaction.followup.send(
                f"Impossible de créer les rôles de couleur ({e.text or e.status}). "
                "Le bot a-t-il la permission **Gérer les rôles** ?",
                ephemeral=True,
            )
            return
        await shop_roles.set_role_ids(guild.id, role_ids)
        lines = ["✅ Boutique configurée : 12 rôles de couleur (8 de base, 4 premium)."]
        lines.append(f"Rôles créés : {len(created)}" if created else "Rôles de couleur : déjà présents, replacés.")
        blocked = levels_setup.roles_out_of_reach(
            guild.me, [r for r in (guild.get_role(i) for i in role_ids.values()) if r is not None]
        )
        if blocked:
            lines.append(
                "⚠️ Monte le rôle du bot au-dessus de ces rôles, sinon il ne pourra pas les donner : "
                + ", ".join(blocked)
            )
        lines.append("Garde les rôles de couleur **au-dessus** des rôles de niveau, sinon la couleur ne se voit pas.")
        if staff is not None or vitrine is not None:
            await get_pool().execute(
                "UPDATE shop_config SET staff_channel_id = COALESCE($2, staff_channel_id),"
                " vitrine_channel_id = COALESCE($3, vitrine_channel_id) WHERE guild_id = $1",
                guild.id,
                staff.id if staff else None,
                vitrine.id if vitrine else None,
            )
            if staff is not None:
                lines.append(f"✍️ Les demandes (titre perso, rôle perso, mise en avant) arrivent dans {staff.mention}.")
            if vitrine is not None:
                lines.append(f"📣 Les mises en avant sont publiées dans {vitrine.mention} (seul le bot doit y écrire).")
        if salon is not None:
            lines.append(await self._setup_showcase(guild, salon))
        await interaction.followup.send("\n".join(lines), ephemeral=True)

    async def _setup_showcase(self, guild: discord.Guild, salon: discord.TextChannel) -> str:
        pool = get_pool()
        old = await pool.fetchrow(
            "SELECT showcase_channel_id, showcase_message_id FROM shop_config WHERE guild_id = $1", guild.id
        )
        if old and old["showcase_message_id"] and old["showcase_channel_id"] != salon.id:
            await delete_setup_messages(self.bot, old["showcase_channel_id"], [old["showcase_message_id"]])
        await pool.execute(
            """
            UPDATE shop_config SET showcase_channel_id = $2,
                showcase_message_id = CASE WHEN showcase_channel_id = $2 THEN showcase_message_id END
            WHERE guild_id = $1
            """,
            guild.id,
            salon.id,
        )
        cog = self.bot.cogs.get("ShopCog")
        if cog is None:
            return "⚠️ La boutique n'est pas chargée : vitrine non publiée."
        try:
            await cog.refresh_showcase(guild.id)  # type: ignore[attr-defined]
        except discord.HTTPException as e:
            return f"⚠️ Vitrine non publiée dans {salon.mention} ({e.text or e.status})."
        if await levels_service.active_season(guild.id) is None:
            return (
                f"🛍️ Vitrine publiée dans {salon.mention} : elle annonce l'ouverture, "
                "le catalogue s'affiche au lancement."
            )
        return f"🛍️ Vitrine publiée dans {salon.mention}."

    @setup.command(name="classements", description="Publier les classements (niveaux, vocal, pièces) dans un salon.")
    @app_commands.describe(salon="Salon des trois classements, mis à jour toutes les heures")
    @app_commands.default_permissions(manage_guild=True)
    async def setup_rankings(self, interaction: discord.Interaction, salon: discord.TextChannel) -> None:
        await interaction.response.defer(ephemeral=True)
        cog = self.bot.cogs.get("RankingsCog")
        if cog is None:
            await interaction.followup.send("Les classements ne sont pas chargés.", ephemeral=True)
            return
        columns = ["xp_message_id", "voice_message_id", "text_message_id"]
        await _clear_previous(self.bot, interaction.guild_id, "rankings_config", columns)
        await get_pool().execute(
            """
            INSERT INTO rankings_config (guild_id, channel_id) VALUES ($1, $2)
            ON CONFLICT (guild_id) DO UPDATE SET channel_id = EXCLUDED.channel_id,
                xp_message_id = NULL, voice_message_id = NULL, text_message_id = NULL
            """,
            interaction.guild_id,
            salon.id,
        )
        if await levels_service.active_season(interaction.guild_id) is None:
            # Before the launch: keep the old boards running, publish these when the season opens.
            await interaction.followup.send(
                f"✅ Classements enregistrés pour {salon.mention}. Ils seront publiés au lancement de la "
                "saison ; d'ici là, les anciens classements continuent.",
                ephemeral=True,
            )
            return
        await cog.refresh_boards(interaction.guild_id)  # type: ignore[attr-defined]
        await rankings.retire_old_boards(interaction.guild_id)
        await interaction.followup.send(
            f"✅ Classements publiés dans {salon.mention}, mis à jour toutes les heures.\n"
            "Les anciens classements (vocal, pièces, gains des paris) ne sont plus mis à jour : "
            "tu peux supprimer leurs messages. Le panneau des pièces (récompense du jour) reste en place.",
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(SetupCog(bot))

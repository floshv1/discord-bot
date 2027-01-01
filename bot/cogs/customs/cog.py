"""LoL 5v5 customs: a signup card replaces the group's poll, lol-amis builds the teams.

lol-amis is the source of truth for players, links (person.discord_id), ratings and games; this
cog only keeps the evening's own state (service.py) and talks to members. Cards are redrawn off
a dirty set on a short ticker through `edit_card` — never edited from a button callback.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import io
import json
import random
import time

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks
from loguru import logger

from bot.cogs.achievements import service as achievements
from bot.cogs.betting.placement import resolve
from bot.cogs.customs import embeds, picture, rules, service, stats, stats_picture
from bot.cogs.customs.lolamis import LinkTaken, LolAmisClient, LolAmisError, Person, Teams
from bot.cogs.customs.views import (
    NOT_LISTED,
    CaptainsPicker,
    CustomButton,
    FormatPicker,
    PairPicker,
    PersonPicker,
    SwapPicker,
    card_view,
)
from bot.cogs.shop import faces
from bot.core.discord_utils import edit_card, edits_paused, pause_edits
from bot.render.member import Look

DOWN = "Le générateur d'équipes (lol-amis) ne répond pas — réessaie dans un instant."
NOT_SET_UP = "Les customs ne sont pas configurées sur ce bot."
PLAYERS_ONLY = "C'est réservé aux inscrits, à l'organisateur et aux modos. Clique d'abord **✋ Je joue**."
ORGANISER_OR_MOD = "Seul l'organisateur ou un modo peut faire ça."
DRAFTING = "Les capitaines sont en train de choisir. Termine ou abandonne leur choix d'abord."
PLAYED = "Cette partie est déjà jouée."
TOO_LATE = "Les équipes ont changé entre-temps — réessaie."
PERSONS_TTL = 60.0
# While the captains pick, only these do something: the others would change the players under them.
DRAFT_ACTIONS = {"pick", "undraft", "join", "leave", "guest", "end", "cancel"}


class Refused(Exception):
    """The click cannot be honoured; the text is for the member."""


def _jump(guild_id: int, channel_id: int, message_id: int | None) -> str:
    return f"https://discord.com/channels/{guild_id}/{channel_id}/{message_id or ''}"


class CustomsCog(commands.Cog):
    custom = app_commands.Group(name="custom", description="Customs LoL 5v5", guild_only=True)

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.config = bot.config  # type: ignore[attr-defined]
        self.client: LolAmisClient | None = None
        self._session: aiohttp.ClientSession | None = None
        self._dirty: set[int] = set()
        self._threadless: set[int] = set()  # customs whose thread Discord refused, until a restart
        self._persons: dict[int, Person] = {}
        self._persons_at: float | None = None  # None = never loaded: stale whatever the clock says
        self._ticking = False
        self._create_locks: dict[int, asyncio.Lock] = {}
        self._push_locks: dict[int, asyncio.Lock] = {}

    # --- lifecycle --------------------------------------------------------

    async def cog_load(self) -> None:
        self.bot.add_dynamic_items(CustomButton)
        if not self.config.lolamis_url:
            logger.info("Customs: LOLAMIS_URL unset — the feature is off.")
            return
        self._session = aiohttp.ClientSession()
        self.client = LolAmisClient(self.config.lolamis_url, self._session)
        logger.info(f"Customs: using lol-amis at {self.config.lolamis_url}.")
        self.card_ticker.start()
        self.minute_ticker.start()
        self.name_ticker.start()

    async def cog_unload(self) -> None:
        self.card_ticker.cancel()
        self.minute_ticker.cancel()
        self.name_ticker.cancel()
        if self._session:
            await self._session.close()

    # --- helpers ----------------------------------------------------------

    def mark_dirty(self, custom_id: int) -> None:
        self._dirty.add(custom_id)

    async def persons(self, *, fresh: bool = False) -> dict[int, Person]:
        if fresh or self._persons_at is None or time.monotonic() - self._persons_at > PERSONS_TTL:
            assert self.client is not None
            self._persons = {p.id: p for p in await self.client.list_persons()}
            self._persons_at = time.monotonic()
        return self._persons

    async def person_of(self, discord_id: int, *, fresh: bool = True) -> Person | None:
        did = str(discord_id)
        return next((p for p in (await self.persons(fresh=fresh)).values() if p.discord_id == did), None)

    @staticmethod
    async def reply(interaction: discord.Interaction, text: str, **kw) -> None:
        if interaction.response.is_done():
            await interaction.followup.send(text, ephemeral=True, **kw)
        else:
            await interaction.response.send_message(text, ephemeral=True, **kw)

    @staticmethod
    def is_mod(interaction: discord.Interaction) -> bool:
        perms = getattr(interaction.user, "guild_permissions", None)
        return bool(perms and perms.manage_messages)

    def guarded(self, callback):
        """Picker callbacks run outside `handle`'s try and `tree.on_error` never sees views:
        without this, a lol-amis failure there leaves the member on « is thinking… » forever."""

        async def run(interaction: discord.Interaction, *args) -> None:
            try:
                await callback(interaction, *args)
            except LolAmisError as exc:
                logger.warning(f"Customs picker: lol-amis failed: {exc}")
                await self.reply(interaction, DOWN)
            except Refused as exc:
                await self.reply(interaction, str(exc))
            except (ValueError, KeyError):
                await self.reply(interaction, "Choix invalide — réessaie.")

        return run

    # --- commands ---------------------------------------------------------

    @custom.command(name="lancer", description="Ouvre l'inscription à une custom 5v5.")
    @app_commands.describe(
        heure="Heure fixe, ex. 21h ou 21h30", creneaux="Ou plusieurs créneaux à voter, ex. « 20h 21h 22h »"
    )
    async def launch_command(
        self, interaction: discord.Interaction, heure: str | None = None, creneaux: str | None = None
    ) -> None:
        await self.launch(interaction, heure=heure, creneaux=creneaux)

    async def launch(self, interaction: discord.Interaction, *, heure: str | None, creneaux: str | None) -> None:
        if self.client is None:
            await self.reply(interaction, NOT_SET_UP)
            return
        cfg = await service.get_config(interaction.guild_id)
        if cfg is None:
            await self.reply(
                interaction, "Les customs ne sont pas configurées — un admin doit lancer `/setup customs`."
            )
            return
        if (heure is None) == (creneaux is None):
            await self.reply(interaction, "Donne **soit** une `heure`, **soit** des `creneaux` à voter.")
            return
        now = discord.utils.utcnow()
        try:
            start_at = rules.parse_time(heure, now) if heure else None
            slots = rules.parse_slots(creneaux, now) if creneaux else []
        except ValueError as exc:
            await self.reply(interaction, f"{exc}. Exemples : `21h`, `21h30`, `20h 21h 22h`.")
            return
        channel = interaction.guild.get_channel(cfg["channel_id"])
        if channel is None:
            await self.reply(interaction, "Le salon des customs n'existe plus — relance `/setup customs`.")
            return
        await interaction.response.defer(ephemeral=True)
        try:
            cid = await service.create_custom(
                interaction.guild_id, interaction.user.id, channel.id, "vote" if slots else "fixed", start_at, slots
            )
        except service.AlreadyOpen as exc:
            row = await service.get(exc.custom_id)
            link = _jump(interaction.guild_id, row["channel_id"], row["message_id"]) if row else ""
            await self.reply(interaction, f"Une custom est déjà ouverte : {link}")
            return
        embed, view, _ = await self.render(cid)  # a new custom takes signups: no picture yet
        ping = f"<@&{cfg['role_id']}>" if cfg["role_id"] else None
        msg = await channel.send(
            content=ping, embed=embed, view=view, allowed_mentions=discord.AllowedMentions(roles=True)
        )
        await service.set_message(cid, msg.id)
        await self.reply(interaction, f"Custom ouverte : {msg.jump_url}")

    @custom.command(name="classement", description="Le classement des customs : victoires, KDA, notes, duos, records.")
    @app_commands.describe(tri="Classer par… (note par défaut)")
    @app_commands.choices(tri=[app_commands.Choice(name=label, value=key) for key, label in stats.SORTS.items()])
    async def ranking_command(self, interaction: discord.Interaction, tri: str = "note") -> None:
        await self.show_ranking(interaction, tri)

    @custom.command(name="stats", description="Tes stats en custom, ou celles d'un membre.")
    @app_commands.describe(membre="Toi par défaut")
    async def stats_command(self, interaction: discord.Interaction, membre: discord.Member | None = None) -> None:
        await self.show_player(interaction, membre or interaction.user)

    async def show_ranking(self, interaction: discord.Interaction, sort: str) -> None:
        if self.client is None:
            await self.reply(interaction, NOT_SET_UP)
            return
        await interaction.response.defer()
        try:
            data, games, persons = await asyncio.gather(self.client.stats(), self.client.games(), self.persons())
            rows = stats.ranking(data, games, persons)
            fields = stats.highlights(data)
        except (LolAmisError, KeyError, TypeError, ValueError) as exc:
            logger.warning(f"Customs ranking: lol-amis failed: {exc!r}")
            await interaction.followup.send(DOWN)
            return
        if not rows:
            await interaction.followup.send("Aucune partie de custom jouée pour l'instant.")
            return
        did = str(interaction.user.id)
        asker = next((p.id for p in persons.values() if p.discord_id == did), None)
        sort = stats.usable_sort(rows, sort)
        shown = stats.shown(stats.ordered(rows, sort), asker)
        embed = discord.Embed(color=discord.Color.gold())
        if any(r.games < stats.MIN_GAMES for _, r in shown):
            embed.set_footer(text=f"Moins de {stats.MIN_GAMES} parties : classé après les autres.")
        for title, text in fields:
            embed.add_field(name=title, value=text, inline=False)

        async def draw() -> bytes:
            looks = await self._person_looks(interaction.guild, [persons[r.person_id] for _, r in shown])
            return await asyncio.to_thread(stats_picture.render_ranking, shown, looks, sort, asker)

        await self._send_drawn(
            interaction, embed, draw, stats_picture.RANKING_FILE, "🏆 Classement des customs", stats.ranking_text(shown)
        )

    async def show_player(self, interaction: discord.Interaction, member: discord.Member | discord.User) -> None:
        if self.client is None:
            await self.reply(interaction, NOT_SET_UP)
            return
        await interaction.response.defer()
        own, name = member.id == interaction.user.id, discord.utils.escape_markdown(member.display_name)
        try:
            person = await self.person_of(member.id, fresh=False) or await self.person_of(member.id)
            if person is None:
                who = "Ton compte n'est pas relié" if own else f"Le compte de {name} n'est pas relié"
                await interaction.followup.send(f"{who} à un joueur lol-amis : `/custom lien` pour le faire.")
                return
            data = stats.player(await self.client.player_stats(person.id))
        except (LolAmisError, KeyError, TypeError, ValueError) as exc:
            logger.warning(f"Customs stats: lol-amis failed: {exc!r}")
            await interaction.followup.send(DOWN)
            return
        if not data.games:
            who = "Tu n'as" if own else f"{name} n'a"
            await interaction.followup.send(f"{who} pas encore joué de custom.")
            return

        async def draw() -> bytes:
            look = (await self._person_looks(interaction.guild, [person]))[person.id]
            return await asyncio.to_thread(stats_picture.render_player, look, person.rank_label or None, data)

        embed = discord.Embed(description=stats.player_footer(data) or None, color=discord.Color.gold())
        await self._send_drawn(
            interaction, embed, draw, stats_picture.PLAYER_FILE, f"📊 Customs de {name}", stats.player_text(data)
        )

    async def _person_looks(self, guild, persons: list[Person]) -> dict[int, Look]:
        """The look of each player: their Discord member's, or just their lol-amis name."""
        linked = {p.id: int(p.discord_id) for p in persons if p.discord_id}
        looks = await faces.member_looks(guild, linked.values())
        return {p.id: looks.get(linked.get(p.id, 0)) or Look(faces.drawable_name(p.name, "?")) for p in persons}

    async def _send_drawn(self, interaction: discord.Interaction, embed, draw, filename: str, title: str, text: str):
        """The embed with its picture, or with `title` and `text` when it cannot be drawn or attached."""
        png = None
        if interaction.app_permissions.attach_files:
            try:
                png = await draw()
            except Exception:
                logger.exception(f"Customs: could not draw {filename}")
        quiet = discord.AllowedMentions.none()
        if png is None:
            embed.title = title
            embed.description = "\n\n".join(part for part in (text, embed.description) if part)
            await interaction.followup.send(embed=embed, allowed_mentions=quiet)
            return
        embed.set_image(url=f"attachment://{filename}")
        file = discord.File(io.BytesIO(png), filename=filename, description=title)
        await interaction.followup.send(embed=embed, file=file, allowed_mentions=quiet)

    @custom.command(name="lien", description="Relie ton compte Discord à ton joueur lol-amis (ou corrige-le).")
    @app_commands.describe(membre="(modo) relier quelqu'un d'autre")
    async def link_command(self, interaction: discord.Interaction, membre: discord.Member | None = None) -> None:
        if self.client is None:
            await self.reply(interaction, NOT_SET_UP)
            return
        target = membre or interaction.user
        if target.id != interaction.user.id and not self.is_mod(interaction):
            await self.reply(interaction, "Seul un modo peut relier quelqu'un d'autre.")
            return
        await interaction.response.defer(ephemeral=True)
        try:
            persons = sorted((await self.persons(fresh=True)).values(), key=lambda p: p.name.lower())
        except LolAmisError:
            await self.reply(interaction, DOWN)
            return

        async def picked(i: discord.Interaction, value: int | str) -> None:
            await i.response.defer(ephemeral=True)
            pid = (
                await self.not_listed(i, target.id)
                if value == NOT_LISTED
                else await self.link_member(i, target.id, value)
            )
            if pid is not None:
                name = self._persons[pid].name if pid in self._persons else f"#{pid}"
                await self.reply(i, f"✅ {target.mention} est relié à **{name}**.")

        await self.reply(
            interaction,
            f"Choisis le joueur lol-amis de {target.mention} :",
            view=PersonPicker(persons, self.guarded(picked), placeholder="Joueur…", allow_new=True),
        )

    @custom.command(name="corriger", description="(modo) Corrige le gagnant d'une partie de la dernière custom.")
    @app_commands.describe(partie="Numéro de la partie", gagnant="Équipe gagnante")
    @app_commands.choices(
        gagnant=[app_commands.Choice(name="Bleu", value="blue"), app_commands.Choice(name="Rouge", value="red")]
    )
    @app_commands.default_permissions(manage_messages=True)
    async def correct_command(self, interaction: discord.Interaction, partie: int, gagnant: str) -> None:
        if self.client is None:
            await self.reply(interaction, NOT_SET_UP)
            return
        await interaction.response.defer(ephemeral=True)
        cid = await service.latest_id(interaction.guild_id)
        game = await service.correct_winner(cid, partie, gagnant) if cid else None
        if game is None:
            await self.reply(interaction, "Partie introuvable, ou pas encore jouée.")
            return
        ok = await self._push_result(cid, partie, rules.teams_of(game), gagnant, game["lolamis_game_id"])
        self.mark_dirty(cid)
        await self.reply(interaction, "✅ Corrigé." if ok else DOWN)

    # --- the one entry point for card buttons -----------------------------

    async def handle(self, interaction: discord.Interaction, action: str, cid: int, arg: int | None) -> None:
        custom = await service.get(cid)
        if custom is None or custom["status"] not in ("signup", "teams"):
            await self.reply(interaction, "Cette custom est terminée.")
            return
        if self.client is None:
            await self.reply(interaction, NOT_SET_UP)
            return
        handler = {
            "join": self._join,
            "leave": self._leave,
            "vote": self._vote,
            "validate": self._validate,
            "guest": self._guest,
            "cancel": self._cancel,
            "gen": self._generate,
            "regen": self._regenerate,
            "swap": self._swap,
            "win": self._win,
            "fix": self._fix,
            "replace": self._replace,
            "unavail": self._unavailable,
            "pick": self._pick,
            "undraft": self._undraft,
            "next": self._next,
            "end": self._end,
        }.get(action)
        if handler is None:
            await self.reply(interaction, "Bouton inconnu.")
            return
        if _draft_of(custom) and action not in DRAFT_ACTIONS:
            await self.reply(interaction, DRAFTING)
            return
        try:
            await handler(interaction, custom, arg)
        except Refused as exc:
            await self.reply(interaction, str(exc))
        except LolAmisError as exc:
            logger.warning(f"Customs {cid} {action}: lol-amis failed: {exc}")
            await self.reply(interaction, DOWN)

    def _organiser(self, interaction: discord.Interaction, custom) -> bool:
        return interaction.user.id == custom["organiser_id"]

    async def _check_player(self, interaction: discord.Interaction, custom) -> None:
        """Anyone signed up runs the evening, waiting list included: it must not stop when one person leaves."""
        if self._organiser(interaction, custom) or self.is_mod(interaction):
            return
        if not any(s["user_id"] == interaction.user.id for s in await service.signups(custom["id"])):
            raise Refused(PLAYERS_ONLY)

    async def _did(self, interaction: discord.Interaction, cid: int, emoji: str, what: str) -> None:
        """Show `what` on the card as the last thing done, and redraw it."""
        try:
            await service.set_action(cid, f"{emoji} <@{interaction.user.id}> {what}")
        except Exception:
            logger.exception(f"Customs {cid}: could not note the last action")  # what was done stands
        self.mark_dirty(cid)

    # --- linking ----------------------------------------------------------

    async def link_member(self, interaction: discord.Interaction, discord_id: int, person_id: int) -> int | None:
        """Link `discord_id` to `person_id`, moving it off any player it was on. None = refused."""
        assert self.client is not None
        did = str(discord_id)
        persons = await self.persons(fresh=True)
        current = next((p for p in persons.values() if p.discord_id == did), None)
        if current is not None and current.id == person_id:
            return person_id
        target = persons.get(person_id)
        # A player already linked to someone else is theirs: only a mod may reassign it, or any
        # member could quietly play under somebody else's ratings.
        if target is not None and target.discord_id and target.discord_id != did and not self.is_mod(interaction):
            await self.reply(interaction, f"**{target.name}** est déjà relié à un autre membre. Demande à un modo.")
            return None
        try:
            if current is not None:
                await self.client.link(current.id, None)
            await self.client.link(person_id, did)
        except LolAmisError as exc:
            if current is not None:  # don't leave the member unlinked by a half-done move
                try:
                    await self.client.link(current.id, did)
                except LolAmisError:
                    logger.warning(f"Customs: could not restore link {did} -> {current.id}")
            if isinstance(exc, LinkTaken):
                await self.reply(interaction, f"Ce compte est déjà relié à **{exc.holder_name}**. Demande à un modo.")
                return None
            raise
        await self.persons(fresh=True)
        await self._sync_quietly(getattr(interaction, "guild", None))
        return person_id

    async def not_listed(self, interaction: discord.Interaction, discord_id: int) -> int | None:
        """« Je ne suis pas dans la liste » — create the player, unless an earlier click already did."""
        assert self.client is not None
        # Two pickers resolved together must not both create: serialise per member.
        async with self._create_locks.setdefault(discord_id, asyncio.Lock()):
            existing = await self.person_of(discord_id)
            if existing is not None:
                return existing.id
            member = interaction.user if interaction.user.id == discord_id else None
            name = discord_tag(member) or str(discord_id)
            try:
                person = await self.client.create_person(name, str(discord_id))
            except LinkTaken as exc:
                return exc.holder_id
            await self.persons(fresh=True)
            return person.id

    async def _ensure_linked(self, interaction: discord.Interaction, then) -> Person | None:
        """The member's player, or None after showing them the picker (which calls `then`)."""
        person = await self.person_of(interaction.user.id)
        if person is not None:
            return person
        free = sorted((p for p in self._persons.values() if p.discord_id is None), key=lambda p: p.name.lower())

        async def picked(i: discord.Interaction, value: int | str) -> None:
            await i.response.defer(ephemeral=True)
            pid = (
                await self.not_listed(i, i.user.id)
                if value == NOT_LISTED
                else await self.link_member(i, i.user.id, value)
            )
            if pid is not None:
                await then(i, pid)

        await self.reply(
            interaction,
            "Première fois : choisis ton joueur lol-amis (une seule fois, c'est retenu).",
            view=PersonPicker(free, self.guarded(picked), placeholder="Qui es-tu ?", allow_new=True),
        )
        return None

    # --- signup-phase actions ---------------------------------------------

    async def _join(self, interaction, custom, _arg) -> None:
        await interaction.response.defer(ephemeral=True)

        async def sign(i: discord.Interaction, pid: int) -> None:
            ok = await service.add_signup(custom["id"], i.user.id, pid)
            self.mark_dirty(custom["id"])
            await self.reply(i, "✅ Inscrit !" if ok else "Tu es déjà inscrit.")

        person = await self._ensure_linked(interaction, sign)
        if person is not None:
            await sign(interaction, person.id)

    async def _leave(self, interaction, custom, _arg) -> None:
        mine = {s["person_id"] for s in await service.signups(custom["id"]) if s["user_id"] == interaction.user.id}
        draft = _draft_of(custom)
        if draft and mine & set(_draft_ids(draft)):
            raise Refused(DRAFTING)
        game = await self._current_game(custom["id"]) if custom["status"] == "teams" else None
        if game is not None and game["winner"] is None and mine & set(rules.teams_of(game).person_ids()):
            raise Refused("Tu es dans la partie en cours : utilise **🔁 Remplacer**.")
        removed = await service.remove_signup(custom["id"], interaction.user.id)
        await service.remove_votes(custom["id"], interaction.user.id)
        self.mark_dirty(custom["id"])
        await self.reply(interaction, "🚪 Retiré." if removed else "Tu n'étais pas inscrit.")

    async def _vote(self, interaction, custom, arg) -> None:
        await interaction.response.defer(ephemeral=True)
        slot = dt.datetime.fromtimestamp(arg, dt.UTC)

        async def cast(i: discord.Interaction, _pid: int) -> None:
            on = await service.toggle_vote(custom["id"], slot, i.user.id)
            await self._maybe_auto_win(custom["id"])
            self.mark_dirty(custom["id"])
            await self.reply(i, f"{'✅' if on else '↩️'} {embeds.hhmm(slot)}")

        person = await self._ensure_linked(interaction, cast)
        if person is not None:
            await cast(interaction, person.id)

    async def _maybe_auto_win(self, cid: int) -> None:
        votes = await service.votes(cid)
        winner = rules.vote_winner({slot: len(users) for slot, users in votes.items()})
        if winner is not None:
            await service.claim_vote_win(cid, winner, await self._persons_by_user())

    async def _persons_by_user(self) -> dict[int, int]:
        return {int(p.discord_id): p.id for p in (await self.persons(fresh=True)).values() if p.discord_id}

    async def _validate(self, interaction, custom, arg) -> None:
        slot = dt.datetime.fromtimestamp(arg, dt.UTC)
        voted = interaction.user.id in (await service.votes(custom["id"])).get(slot, [])
        if not (voted or self._organiser(interaction, custom) or self.is_mod(interaction)):
            raise Refused("Seuls ceux qui ont voté pour ce créneau, l'organisateur et les modos peuvent le valider.")
        await interaction.response.defer(ephemeral=True)
        ok = await service.claim_vote_win(custom["id"], slot, await self._persons_by_user())
        if ok:
            await self._did(interaction, custom["id"], "✅", f"a validé {embeds.hhmm(slot)}")
        await self.reply(interaction, f"✅ Va pour {embeds.hhmm(slot)}." if ok else "Le créneau est déjà choisi.")

    async def _unavailable(self, interaction, custom, _arg) -> None:
        if custom["mode"] != "vote":
            raise Refused("Le créneau est déjà choisi.")
        on = await service.set_unavailable(custom["id"], interaction.user.id)
        self.mark_dirty(custom["id"])
        await self.reply(interaction, "❌ Noté, tu n'es pas dispo." if on else "↩️ C'est retiré.")

    async def _guest(self, interaction, custom, _arg) -> None:
        await self._check_player(interaction, custom)
        await interaction.response.defer(ephemeral=True)
        taken = {s["person_id"] for s in await service.signups(custom["id"])}
        free = sorted(
            (p for p in (await self.persons(fresh=True)).values() if p.id not in taken), key=lambda p: p.name.lower()
        )

        async def picked(i: discord.Interaction, value: int | str) -> None:
            person = self._persons.get(int(value))  # a member on Discord keeps their account, and its rights
            user_id = int(person.discord_id) if person and person.discord_id else None
            ok = await service.add_signup(custom["id"], user_id, int(value))
            self.mark_dirty(custom["id"])
            await i.response.send_message("✅ Ajouté." if ok else "Déjà inscrit.", ephemeral=True)

        await self.reply(
            interaction,
            "Ajouter un joueur :",
            view=PersonPicker(free, self.guarded(picked), placeholder="Joueur…", allow_new=False),
        )

    async def _cancel(self, interaction, custom, _arg) -> None:
        if not (self._organiser(interaction, custom) or self.is_mod(interaction)):
            await self.reply(interaction, ORGANISER_OR_MOD)
            return
        await service.end(custom["id"], "cancelled")
        self.mark_dirty(custom["id"])
        await self.reply(interaction, "❌ Custom annulée.")

    # --- teams-phase actions (the evening) --------------------------------

    async def _roster_ids(self, cid: int) -> list[int]:
        players, _ = rules.split_roster(list(await service.signups(cid)))
        return [s["person_id"] for s in players]

    async def _current_game(self, cid: int):
        games = await service.games(cid)
        return games[-1] if games else None

    async def _roster_for(self, cid: int, number: int | None) -> tuple[list[int], object]:
        """The ten to split and the last game: the next game's roster, or the players of game `number`, being
        redone. Read again at every step: a picker may have stayed open while others played on."""
        custom = await service.get(cid)
        if custom is None or custom["status"] not in ("signup", "teams"):
            raise Refused("Cette custom est terminée.")
        if _draft_of(custom):
            raise Refused(DRAFTING)
        last = await self._current_game(cid)
        if number is not None:
            if last is None or last["number"] != number or last["winner"] is not None:
                raise Refused(PLAYED)
            return rules.teams_of(last).person_ids(), last
        if last is not None and last["winner"] is None:
            raise Refused("Une partie est déjà en cours : donne d'abord son gagnant.")
        ids = await self._roster_ids(cid)
        if len(ids) != rules.PLAYERS:
            raise Refused(f"Il faut {rules.PLAYERS} inscrits (là : {len(ids)}).")
        return ids, last

    async def _offer_formats(self, interaction, custom, number: int | None) -> None:
        await self._check_player(interaction, custom)
        ids, last = await self._roster_for(custom["id"], number)
        formats = [rules.BALANCED, rules.CAPTAINS, rules.RANDOM]
        if number is None and _same_ten(last, ids):
            formats.append(rules.REMATCH)

        async def chosen(i: discord.Interaction, fmt: str) -> None:
            await i.response.defer(ephemeral=True)
            await self._make_teams(i, custom["id"], fmt, number)

        lines = [f"{e} **{name}** : {what}" for e, name, what in (rules.FORMATS[f] for f in formats)]
        await self.reply(
            interaction,
            "Comment fait-on les équipes ?\n" + "\n".join(lines),
            view=FormatPicker(formats, self.guarded(chosen)),
        )

    async def _generate(self, interaction, custom, _arg) -> None:
        if custom["status"] != "signup":
            raise Refused("Les équipes sont déjà générées.")
        await self._offer_formats(interaction, custom, None)

    async def _next(self, interaction, custom, _arg) -> None:
        await self._offer_formats(interaction, custom, None)

    async def _regenerate(self, interaction, custom, _arg) -> None:
        await self._check_player(interaction, custom)
        game = await self._current_game(custom["id"])
        if game is None or game["winner"] is not None:
            raise Refused(PLAYED)
        await self._offer_formats(interaction, custom, game["number"])

    async def _make_teams(self, interaction, cid: int, fmt: str, number: int | None) -> None:
        assert self.client is not None
        ids, last = await self._roster_for(cid, number)
        series = None
        if fmt == rules.CAPTAINS:
            await self._offer_captains(interaction, cid, ids, number)
            return
        if fmt == rules.REMATCH:
            if number is not None or not _same_ten(last, ids):
                raise Refused("La revanche demande les dix mêmes joueurs.")
            series = last["series"]  # type: ignore[index]
            teams = await self.client.evaluate(rules.rematch(rules.teams_of(last)))
        elif fmt == rules.RANDOM:
            teams = await self.client.evaluate(rules.random_teams(ids, random.Random()))
        else:
            teams = await self.client.generate(ids)
        expected = rules.teams_of(last).to_json() if number is not None else None
        await self._save_teams(interaction, cid, teams, fmt, number, series=series, expected=expected)

    async def _save_teams(
        self,
        interaction,
        cid: int,
        teams: Teams,
        fmt: str,
        number: int | None,
        *,
        series: int | None = None,
        expected: dict | None = None,
        draft: dict | None = None,
    ) -> None:
        """Write the next game, or game `number` again if its teams are still `expected`."""
        if number is None:
            # lol-amis took a moment: somebody may have left since. (Not during a draft: they cannot.)
            if draft is None and set(await self._roster_ids(cid)) != set(teams.person_ids()):
                raise Refused("Les inscrits ont changé entre-temps — réessaie.")
            if await service.add_game(cid, teams.to_json(), fmt, series, draft=draft) is None:
                raise Refused("Une partie est déjà en cours (double clic ?).")
        elif not await service.set_game_teams(
            cid, number, teams.to_json(), expected=expected, fmt=fmt, series=number, draft=draft
        ):
            raise Refused(TOO_LATE)
        emoji, name, _ = rules.FORMATS[fmt]
        await self._did(interaction, cid, emoji, f"a {'lancé' if number is None else 'refait'} les équipes : {name}")
        await self.reply(interaction, f"{emoji} Équipes prêtes.")

    # --- captains ---------------------------------------------------------

    async def _offer_captains(self, interaction, cid: int, ids: list[int], number: int | None) -> None:
        persons = await self.persons()

        async def started(i: discord.Interaction, blue: int, red: int) -> None:
            await i.response.defer(ephemeral=True)
            now, last = await self._roster_for(cid, number)
            draft = rules.new_draft(blue, red, now, number)
            if number is not None:  # checked again at the last pick
                draft["before"] = rules.teams_of(last).to_json()
            if not await service.start_draft(cid, draft):
                raise Refused(DRAFTING)
            await self._did(i, cid, "👑", "a lancé le choix des capitaines")
            await self.reply(i, "👑 C'est parti : les capitaines choisissent depuis la carte.")

        linked = [pid for pid in ids if pid in persons and persons[pid].discord_id]
        await self.reply(
            interaction,
            "Qui sont les capitaines ?",
            view=CaptainsPicker(_labels(ids, persons), linked, self.guarded(started)),
        )

    async def _pick(self, interaction, custom, _arg) -> None:
        cid, draft = custom["id"], _draft_of(custom)
        if draft is None:
            raise Refused("Le choix des capitaines est terminé.")
        await interaction.response.defer(ephemeral=True)
        persons = await self.persons()
        captain = draft["captains"][0 if rules.draft_turn(draft) == "blue" else 1]
        person = persons.get(captain)
        is_captain = person is not None and person.discord_id == str(interaction.user.id)
        if not (is_captain or self._organiser(interaction, custom) or self.is_mod(interaction)):
            raise Refused(f"C'est au tour de {_who(captain, persons)}.")

        async def picked(i: discord.Interaction, pid: int, lane: int) -> None:
            assert self.client is not None
            await i.response.defer(ephemeral=True)
            new = rules.draft_pick(draft, pid, lane)
            done = rules.draft_turn(new) is None
            # Before anything is written: if lol-amis is down, the last pick can simply be made again.
            teams = await self.client.evaluate(rules.draft_teams(new)) if done else None
            if teams is not None:
                await self._save_teams(
                    i, cid, teams, rules.CAPTAINS, draft["game"], expected=draft.get("before"), draft=draft
                )
                return
            if not await service.save_draft(cid, draft, new):
                raise Refused("Ce choix a déjà été fait — reclique **👑 Choisir**.")
            await self._did(i, cid, "👑", f"a pris {_who(pid, persons)} ({embeds.LANES[lane]})")
            await self.reply(i, "✅ Choisi.")

        lanes = [(lane, embeds.LANES[lane]) for lane in rules.draft_lanes(draft)]
        await self.reply(
            interaction,
            "Ton choix :",
            view=PairPicker(("Joueur", _labels(draft["pool"], persons)), ("Poste", lanes), self.guarded(picked)),
        )

    async def _undraft(self, interaction, custom, _arg) -> None:
        await self._check_player(interaction, custom)
        draft = _draft_of(custom)
        if draft is None or not await service.save_draft(custom["id"], draft, None):
            raise Refused("Le choix a avancé entre-temps — réessaie.")
        await self._did(interaction, custom["id"], "↩️", "a abandonné le choix des capitaines")
        await self.reply(interaction, "↩️ Choix abandonné.")

    # --- changing the players ---------------------------------------------

    async def _replace(self, interaction, custom, _arg) -> None:
        await self._check_player(interaction, custom)
        if custom["status"] != "teams":
            raise Refused("Avant les équipes, il suffit de **🚪 Me retirer** et de **✋ Je joue**.")
        cid = custom["id"]
        await interaction.response.defer(ephemeral=True)
        persons = await self.persons(fresh=True)
        ten = await self._playing(cid)

        async def out_picked(i: discord.Interaction, out: int | str) -> None:
            waiting = [s["person_id"] for s in await service.signups(cid) if s["person_id"] not in ten]
            others = sorted(
                (p for p in persons if p not in ten and p not in waiting), key=lambda p: persons[p].name.lower()
            )

            async def in_picked(j: discord.Interaction, into: int | str) -> None:
                await j.response.defer(ephemeral=True)
                await self._swap_in(j, cid, int(out), int(into))

            candidates = [persons[p] for p in (*waiting, *others) if p in persons]
            if not candidates:
                raise Refused("Personne d'autre n'est dans lol-amis.")
            await self.reply(
                i,
                "Qui entre ?",
                view=PersonPicker(
                    candidates,
                    self.guarded(in_picked),
                    placeholder="Remplaçant…",
                    allow_new=False,
                    notes=dict.fromkeys(waiting, "En liste d'attente"),
                ),
            )

        leaving = [persons[p] for p in ten if p in persons]
        if not leaving:
            raise Refused("Personne à remplacer.")
        await self.reply(
            interaction,
            "Qui sort ?",
            view=PersonPicker(leaving, self.guarded(out_picked), placeholder="Joueur qui sort…", allow_new=False),
        )

    async def _playing(self, cid: int) -> list[int]:
        """The ten of the undecided game, or those who would play the next one."""
        game = await self._current_game(cid)
        if game is not None and game["winner"] is None:
            return rules.teams_of(game).person_ids()
        return await self._roster_ids(cid)

    async def _swap_in(self, interaction, cid: int, out: int, into: int) -> None:
        assert self.client is not None
        custom = await service.get(cid)
        if custom is None or custom["status"] != "teams":
            raise Refused("Cette custom est terminée.")
        if _draft_of(custom):
            raise Refused(DRAFTING)
        persons = await self.persons()
        person = persons.get(into)
        user_id = int(person.discord_id) if person and person.discord_id else None
        ten = await self._playing(cid)
        if out not in ten or into in ten:
            raise Refused(TOO_LATE)
        game = await self._current_game(cid)
        if game is not None and game["winner"] is None:
            current = rules.teams_of(game)
            teams = await self.client.evaluate(rules.replace(current, out, into))
            ok = await service.replace_signup(
                cid, out, into, user_id, number=game["number"], expected=current.to_json(), teams=teams.to_json()
            )
        else:
            ok = await service.replace_signup(cid, out, into, user_id)
        if not ok:
            raise Refused(TOO_LATE)
        await self._did(interaction, cid, "🔁", f"a remplacé {_who(out, persons)} par {_who(into, persons)}")
        await self.reply(interaction, "🔁 Remplacé.")

    async def _swap(self, interaction, custom, _arg) -> None:
        await self._check_player(interaction, custom)
        game = await self._current_game(custom["id"])
        if game is None or game["winner"] is not None:
            raise Refused(PLAYED)
        await interaction.response.defer(ephemeral=True)  # persons() may call lol-amis: answer first
        persons = await self.persons()

        async def do_swap(i: discord.Interaction, a: int, b: int) -> None:
            if not i.response.is_done():
                await i.response.defer(ephemeral=True)
            now = await self._current_game(custom["id"])
            if now is None or now["number"] != game["number"] or now["winner"] is not None:
                raise Refused(PLAYED)
            await self.swap_and_score(custom["id"], game["number"], rules.teams_of(now), a, b)
            await self._did(i, custom["id"], "🔀", f"a échangé {_who(a, persons)} et {_who(b, persons)}")
            await self.reply(i, "🔀 Échangés.")

        players = _labels(rules.teams_of(game).person_ids(), persons)
        await self.reply(interaction, "Qui échange sa place ?", view=SwapPicker(players, self.guarded(do_swap)))

    async def swap_and_score(self, cid: int, number: int, current: Teams, a: int, b: int) -> Teams:
        assert self.client is not None
        scored = await self.client.evaluate(rules.swap(current, a, b))
        series = None
        if not rules.same_sides(current, scored):
            # Two other teams, so another series — unless this undoes a swap and they are the last game's again.
            before = next((g for g in await service.games(cid) if g["number"] == number - 1), None)
            again = before is not None and rules.same_sides(rules.rematch(rules.teams_of(before)), scored)
            series = before["series"] if again else number  # type: ignore[index]
        if not await service.set_game_teams(cid, number, scored.to_json(), expected=current.to_json(), series=series):
            raise Refused(TOO_LATE)
        self.mark_dirty(cid)
        return scored

    async def _win(self, interaction, custom, arg) -> None:
        await self._check_player(interaction, custom)
        game = await self._current_game(custom["id"])
        if game is None:
            await self.reply(interaction, "Aucune partie en cours.")
            return
        winner = "blue" if arg == 0 else "red"
        await interaction.response.defer(ephemeral=True)
        # Claim first: two clicks (or two mods) must record the game once.
        played = await service.claim_winner(custom["id"], game["number"], winner)
        if played is None:
            await self.reply(interaction, "Le gagnant de cette partie est déjà enregistré.")
            return
        ok = await self._push_result(custom["id"], game["number"], rules.teams_of({"teams": played}), winner, None)
        await self._did(interaction, custom["id"], "🏆", f"a donné la victoire à {SIDE_NAMES[winner]}")
        await self.reply(
            interaction,
            "🏆 Enregistré." if ok else "🏆 Noté ici, mais lol-amis ne répond pas — `/custom corriger` réessaiera.",
        )

    async def _fix(self, interaction, custom, arg) -> None:
        """A wrong click on the winner. The button carries the side that should have won."""
        await self._check_player(interaction, custom)
        game = await self._current_game(custom["id"])
        if game is None or game["winner"] is None:
            raise Refused("La partie suivante est déjà lancée : demande à un modo (`/custom corriger`).")
        winner = "blue" if arg == 0 else "red"
        await interaction.response.defer(ephemeral=True)
        if not await service.flip_winner(custom["id"], game["number"], winner):
            raise Refused("C'est déjà corrigé.")
        ok = await self._push_result(
            custom["id"], game["number"], rules.teams_of(game), winner, game["lolamis_game_id"]
        )
        await self._did(interaction, custom["id"], "↩️", f"a corrigé : victoire de {SIDE_NAMES[winner]}")
        await self.reply(interaction, "↩️ Corrigé." if ok else f"↩️ Corrigé ici. {DOWN}")

    async def _push_result(self, cid: int, number: int, teams: Teams, winner: str, lolamis_game_id: int | None) -> bool:
        """Send the result to lol-amis. False = lol-amis down; the local winner stands and is retryable.

        One at a time per custom, and earlier unsent results first: a game is recognised by its teams, and
        in a series game 3 has those of game 1."""
        async with self._push_locks.setdefault(cid, asyncio.Lock()):
            games = list(await service.games(cid))
            known = {g["lolamis_game_id"] for g in games if g["lolamis_game_id"]}
            try:
                for g in games:
                    if g["number"] < number and g["winner"] and not g["lolamis_game_id"]:
                        known.add(await self._push_one(cid, g["number"], rules.teams_of(g), g["winner"], None, known))
                    if g["number"] == number:  # a push that was under way when the button was pressed
                        lolamis_game_id = lolamis_game_id or g["lolamis_game_id"]
                await self._push_one(cid, number, teams, winner, lolamis_game_id, known)
            except LolAmisError as exc:
                logger.warning(f"Customs {cid} game {number}: result not pushed to lol-amis: {exc}")
                return False
            return True

    async def _push_one(
        self, cid: int, number: int, teams: Teams, winner: str, gid: int | None, known: set[int]
    ) -> int:
        assert self.client is not None
        if gid is None:
            # A timeout does not mean lol-amis didn't commit: look for this exact game before
            # posting it again, skipping games already tied to another game of the evening.
            gid = await self.client.find_game(teams, exclude=known)
            if gid is None:
                gid = await self.client.record_game(teams, winner)  # type: ignore[arg-type]
                await service.set_lolamis_game_id(cid, number, gid)
                return gid
            await service.set_lolamis_game_id(cid, number, gid)
        await self.client.set_winner(gid, teams, winner)  # type: ignore[arg-type]
        return gid

    async def _end(self, interaction, custom, _arg) -> None:
        if not (self._organiser(interaction, custom) or self.is_mod(interaction)):
            await self.reply(interaction, ORGANISER_OR_MOD)
            return
        if await service.end(custom["id"], "done"):
            players = [s["user_id"] for s in await service.signups(custom["id"]) if s["user_id"]]
            achievements.poke(custom["guild_id"], custom["organiser_id"], *players)
        self.mark_dirty(custom["id"])
        await self.reply(interaction, "🏁 Fin de soirée.")

    # --- rendering --------------------------------------------------------

    async def _teams_picture(self, custom, game, teams: Teams, persons, score: tuple[int, int] | None) -> bytes | None:
        """The teams drawn with what each member bought; None when it cannot be, and the text card is used."""
        try:
            guild = self.bot.get_guild(custom["guild_id"])
            channel = self.bot.get_channel(custom["channel_id"])
            if guild is None or channel is None or not channel.permissions_for(guild.me).attach_files:
                return None  # without the permission the whole edit is refused, buttons included
            slots = [*teams.blue, *teams.red]
            linked = {s.person_id: int(p.discord_id) for s in slots if (p := persons.get(s.person_id)) and p.discord_id}
            known = [persons[s.person_id] for s in slots if s.person_id in persons]
            looks = await self._person_looks(guild, known)

            def players(side) -> list[picture.Player]:
                out = []
                for s in sorted(side, key=lambda s: s.lane):
                    person = persons.get(s.person_id)
                    look = looks.get(s.person_id) or Look("?")
                    rank = (person.rank_label if person else None) or None
                    out.append(picture.Player(look, rank, s.person_id not in linked))
                return out

            return await asyncio.to_thread(
                picture.render_teams,
                game["number"],
                players(teams.blue),
                players(teams.red),
                teams.p_blue,
                score,
                game["winner"],
            )
        except Exception:
            logger.exception("Customs: teams picture failed, showing the text card")
            return None

    async def render(
        self, cid: int, *, draw: bool = True
    ) -> tuple[discord.Embed, discord.ui.View | None, bytes | None]:
        """The card's embed, buttons and attached picture (teams only; `draw=False` for the text card)."""
        custom = await service.get(cid)
        try:
            persons = await self.persons()
        except LolAmisError:
            persons = self._persons  # degraded: stale names, or ids
        # Linked players render as mentions: Discord shows each member's *current* name, and a
        # mention inside an embed never pings. Guests (no Discord) keep their lol-amis name.
        names = {pid: (f"<@{p.discord_id}>" if p.discord_id else p.name) for pid, p in persons.items()}
        ranks = {pid: p.rank_label for pid, p in persons.items()}
        games = list(await service.games(cid))

        if custom["status"] in ("done", "cancelled"):
            reason = "🏁 Fin de soirée." if custom["status"] == "done" else "❌ Annulée ou expirée."
            best = [(names.get(pid, "?"), n) for pid, n in rules.most_wins(games)]
            return embeds.build_closed_embed(custom, games=len(games), best=best, reason=reason), None, None

        draft = _draft_of(custom)
        if draft:
            buttons = [
                CustomButton("pick", cid, label="Choisir", emoji="👑", style=discord.ButtonStyle.primary),
                CustomButton("join", cid, label="Je joue", emoji="✋"),
                CustomButton("undraft", cid, label="Abandonner le choix", emoji="↩️"),
                CustomButton("end", cid, label="Fin de soirée", emoji="🏁", style=discord.ButtonStyle.danger),
            ]
            return embeds.build_draft_embed(custom, draft, names=names, ranks=ranks), card_view(buttons), None

        if custom["status"] == "teams" and games:
            g = games[-1]
            decided = g["winner"] is not None
            teams = rules.teams_of(g)
            score = rules.series_score(games)
            png = await self._teams_picture(custom, g, teams, persons, score) if draw else None
            embed = embeds.build_teams_embed(
                custom,
                number=g["number"],
                teams=teams,
                names=names,
                ranks=ranks,
                winner=g["winner"],
                score=score,
                fmt=g["format"],
                unrecorded=decided and g["lolamis_game_id"] is None,
                picture=picture.FILENAME if png else None,
            )
            if decided:
                # Join/guest stay here: after a withdrawal with no waitlist the evening would
                # otherwise be stuck at 9, with nobody able to fill the gap.
                other = 1 if g["winner"] == "blue" else 0
                buttons = [
                    CustomButton("next", cid, label="Partie suivante", emoji="▶️", style=discord.ButtonStyle.primary),
                    CustomButton("fix", cid, other, label=f"Corriger : {('Bleu', 'Rouge')[other]} gagne", emoji="↩️"),
                    CustomButton("replace", cid, label="Remplacer", emoji="🔁"),
                    CustomButton("join", cid, label="Je joue", emoji="✋", style=discord.ButtonStyle.success),
                    CustomButton("guest", cid, label="Invité", emoji="➕"),
                    CustomButton("leave", cid, label="Me retirer", emoji="🚪"),
                    CustomButton("end", cid, label="Fin de soirée", emoji="🏁", style=discord.ButtonStyle.danger),
                ]
            else:
                buttons = [
                    CustomButton("win", cid, 0, label="Bleu gagne", emoji="🏆", style=discord.ButtonStyle.primary),
                    CustomButton("win", cid, 1, label="Rouge gagne", emoji="🏆", style=discord.ButtonStyle.danger),
                    CustomButton("regen", cid, label="Regénérer", emoji="🔄"),
                    CustomButton("swap", cid, label="Échanger", emoji="🔀"),
                    CustomButton("replace", cid, label="Remplacer", emoji="🔁"),
                    CustomButton("join", cid, label="Je joue", emoji="✋"),
                    CustomButton("end", cid, label="Fin de soirée", emoji="🏁"),
                ]
            return embed, card_view(buttons), png

        signups = list(await service.signups(cid))
        players, waiting = rules.split_roster(signups)

        def label(s) -> str:
            return names.get(s["person_id"], f"#{s['person_id']}") + ("" if s["user_id"] else " (invité)")

        if custom["mode"] == "vote":
            slots = await service.slots(cid)
            votes = await service.votes(cid)
            embed = embeds.build_signup_embed(
                custom,
                players=[],
                waiting=[],
                votes=[(slot, [f"<@{u}>" for u in votes.get(slot, [])]) for slot in slots],
                unavailable=[f"<@{u}>" for u in await service.unavailable(cid)],
            )
            buttons = [CustomButton("vote", cid, int(slot.timestamp()), label=embeds.hhmm(slot)) for slot in slots]
            buttons.append(CustomButton("unavail", cid, label="Pas dispo", emoji="🚫"))
            buttons += [
                CustomButton("validate", cid, int(slot.timestamp()), label=f"Valider {embeds.hhmm(slot)}", emoji="✅")
                for slot in slots
            ]
            buttons.append(CustomButton("cancel", cid, label="Annuler", emoji="❌", style=discord.ButtonStyle.danger))
            return embed, card_view(buttons), None

        embed = embeds.build_signup_embed(
            custom, players=[label(s) for s in players], waiting=[label(s) for s in waiting], votes=None
        )
        buttons = [
            CustomButton("join", cid, label="Je joue", emoji="✋", style=discord.ButtonStyle.success),
            CustomButton("leave", cid, label="Me retirer", emoji="🚪"),
            CustomButton("guest", cid, label="Invité", emoji="➕"),
            CustomButton(
                "gen",
                cid,
                label="Générer les équipes",
                emoji="⚔️",
                style=discord.ButtonStyle.primary,
                disabled=len(players) < rules.PLAYERS,
            ),
            CustomButton("cancel", cid, label="Annuler", emoji="❌", style=discord.ButtonStyle.danger),
        ]
        return embed, card_view(buttons), None

    async def redraw(self, cid: int) -> None:
        custom = await service.get(cid)
        if custom is None or custom["message_id"] is None:
            return
        channel = self.bot.get_channel(custom["channel_id"])
        if channel is None:
            return
        if edits_paused(custom["message_id"]):
            self.mark_dirty(cid)
            return
        message = channel.get_partial_message(custom["message_id"])
        embed, view, png = await self.render(cid)
        outcome = await edit_card(
            message, label="customs", embed=embed, view=view, picture=png, picture_name=picture.FILENAME
        )
        if png and outcome in ("failed", "refused"):  # ten players are waiting: the text now, not the picture later
            embed, view, _ = await self.render(cid, draw=False)
            outcome = await edit_card(message, label="customs", embed=embed, view=view, picture=None)
        if outcome == "failed":
            pause_edits(message.id)
        if outcome in ("failed", "paused"):
            self.mark_dirty(cid)

    # --- the players' private thread --------------------------------------

    async def sync_thread(self, cid: int) -> None:
        """Bring the private thread in line with the signups: created at the first one, archived at the end.

        Only called by the card ticker, so never twice at once. The custom never depends on it.
        """
        custom = await service.get(cid)
        if custom is None or custom["message_id"] is None:
            return
        thread_id, closed = custom["thread_id"], custom["status"] in ("done", "cancelled")
        if closed:
            thread = await resolve(self.bot, thread_id) if thread_id else None
            if thread is not None and not thread.archived:
                await thread.edit(archived=True)
            return

        players = {s["user_id"] for s in await service.signups(cid) if s["user_id"]}
        wanted = players | {custom["organiser_id"]}
        if thread_id is None:
            if not players or cid in self._threadless:
                return
            thread = await self._open_thread(custom)
            if thread is None:
                return
            known: set[int] = set()
        else:
            known = set(custom["thread_members"])
            if known == wanted:
                return
            thread = await resolve(self.bot, thread_id)
            if thread is None:  # deleted by a moderator: their call
                return
            if thread.archived:  # Discord archives a quiet thread, and refuses changes in it
                await thread.edit(archived=False)

        members = set(known)
        for uid in sorted(wanted - known):
            if await self._thread_member(thread.add_user, uid):
                members.add(uid)
        for uid in sorted(known - wanted):
            if await self._thread_member(thread.remove_user, uid):
                members.discard(uid)
        await service.set_thread(cid, thread.id, sorted(members))

    async def _open_thread(self, custom):
        channel = self.bot.get_channel(custom["channel_id"])
        if channel is None:
            return None
        when = f" {embeds.hhmm(custom['start_at'])}" if custom["start_at"] else ""
        try:
            thread = await channel.create_thread(
                name=f"⚔️ Custom{when}",
                type=discord.ChannelType.private_thread,
                invitable=False,
                auto_archive_duration=1440,
            )
        except discord.Forbidden:
            self._threadless.add(custom["id"])
            logger.warning("Customs: not allowed to create private threads in {}.", custom["channel_id"])
            return None
        await service.set_thread(custom["id"], thread.id, [])  # first: a failure below must not make a second thread
        card = _jump(custom["guild_id"], custom["channel_id"], custom["message_id"])
        try:
            await thread.send(
                f"Ce fil est réservé aux joueurs de la custom. Les inscriptions et les équipes sont ici : {card}"
            )
        except discord.HTTPException as exc:
            logger.warning(f"Customs: could not post in thread {thread.id}: {exc}")
        return thread

    async def _thread_member(self, change, user_id: int) -> bool:
        """Add or remove one member. False when it is worth another try at the next change."""
        try:
            await change(discord.Object(user_id))
        except discord.NotFound:  # left the server
            return True
        except discord.HTTPException as exc:
            logger.warning(f"Customs: thread member {user_id} not updated: {exc}")
            return False
        return True

    # --- tickers ----------------------------------------------------------

    @tasks.loop(seconds=3)
    async def card_ticker(self) -> None:
        if self._ticking:
            return
        self._ticking = True
        try:
            dirty, self._dirty = self._dirty, set()
            for cid in dirty:
                try:
                    await self.redraw(cid)
                except Exception:
                    logger.exception(f"Customs: could not redraw card {cid}")
                try:
                    await self.sync_thread(cid)
                except Exception:
                    logger.exception(f"Customs: could not update the thread of {cid}")
        finally:
            self._ticking = False

    @card_ticker.before_loop
    async def _before_cards(self) -> None:
        await self.bot.wait_until_ready()

    @card_ticker.error
    async def _cards_error(self, exc: BaseException) -> None:
        logger.opt(exception=exc).error("Customs card ticker crashed — restarting.")
        self.card_ticker.restart()

    @tasks.loop(minutes=1)
    async def minute_ticker(self) -> None:
        # Each step guards itself and the loop never raises: `.error` restarts the task at once,
        # so a deterministic failure used to become a restart loop printing thousands of
        # tracebacks a second. A failing step now costs one log line per minute, not the others.
        now = discord.utils.utcnow()
        try:
            for custom in await service.claim_reminders(now):
                await self._remind(custom)
        except Exception:
            logger.exception("Customs: reminder step failed")
        try:
            for custom in await service.expire_due(now):
                self.mark_dirty(custom["id"])
        except Exception:
            logger.exception("Customs: expiry step failed")

    async def _remind(self, custom) -> None:
        players, _ = rules.split_roster(list(await service.signups(custom["id"])))
        mentions = " ".join(f"<@{s['user_id']}>" for s in players if s["user_id"])
        if not mentions:
            return
        text = f"⏰ Custom dans 15 min ({embeds.hhmm(custom['start_at'])}) : {mentions}"
        ping = discord.AllowedMentions(users=True)
        if custom.get("thread_id"):
            try:
                thread = await resolve(self.bot, custom["thread_id"])
                if thread is not None:
                    await thread.send(text, allowed_mentions=ping)
                    return
            except discord.HTTPException as exc:
                logger.warning(f"Customs: reminder refused by the thread, using the channel: {exc}")
        channel = self.bot.get_channel(custom["channel_id"])
        if channel is not None:
            await channel.send(text, allowed_mentions=ping)

    @minute_ticker.before_loop
    async def _before_minute(self) -> None:
        await self.bot.wait_until_ready()

    @minute_ticker.error
    async def _minute_error(self, exc: BaseException) -> None:
        logger.opt(exception=exc).error("Customs minute ticker crashed — restarting.")
        self.minute_ticker.restart()

    # --- lol-amis names follow Discord tags -------------------------------

    async def sync_names(self, guild: discord.Guild) -> int:
        """Rename every linked player to its member's Discord tag. Returns how many changed.

        The old name is kept as an alias: lol-amis recognises players in screenshots by name
        *and* aliases, so dropping it would break that recognition. Unlinked players and members
        who left the server are left alone.
        """
        assert self.client is not None
        renamed = 0
        for p in (await self.persons(fresh=True)).values():
            if not p.discord_id:
                continue
            tag = discord_tag(guild.get_member(int(p.discord_id)))
            if not tag or tag == p.name:
                continue
            aliases = list(p.aliases)
            if p.name not in aliases:
                aliases.append(p.name)
            await self.client.rename(p.id, tag, aliases)
            renamed += 1
        if renamed:
            await self.persons(fresh=True)
        return renamed

    async def _sync_quietly(self, guild: discord.Guild | None) -> None:
        if guild is None or self.client is None:
            return
        try:
            await self.sync_names(guild)
        except LolAmisError as exc:
            logger.warning(f"Customs: name sync failed: {exc}")

    @tasks.loop(hours=1)
    async def name_ticker(self) -> None:
        # Links typed into the lol-amis UI never pass through the bot: this is what catches them.
        guild = self.bot.get_guild(self.config.guild_id)
        try:
            await self._sync_quietly(guild)
        except Exception:
            logger.exception("Customs: name sync step failed")

    @name_ticker.before_loop
    async def _before_names(self) -> None:
        await self.bot.wait_until_ready()


def discord_tag(member) -> str | None:
    """The member's username (the unique « tag »), not the server nickname: nicknames change
    freely — /reprimand even sets one — and would end up in the lol-amis stats."""
    name = getattr(member, "name", None)
    return name if isinstance(name, str) and name else None


SIDE_NAMES = {"blue": "Bleu", "red": "Rouge"}


def _draft_of(custom) -> dict | None:
    draft = custom.get("draft")
    return json.loads(draft) if isinstance(draft, str) else draft  # asyncpg returns jsonb as text


def _draft_ids(draft: dict) -> list[int]:
    return [*draft["captains"], *draft["pool"], *(pid for side in ("blue", "red") for pid, _ in draft[side])]


def _same_ten(game, ids: list[int]) -> bool:
    return game is not None and game["winner"] is not None and set(rules.teams_of(game).person_ids()) == set(ids)


def _labels(ids: list[int], persons: dict[int, Person]) -> list[tuple[int, str]]:
    return [(pid, persons[pid].name if pid in persons else str(pid)) for pid in ids]


def _who(pid: int, persons: dict[int, Person]) -> str:
    """A mention (never pings from an embed), or the lol-amis name of a guest."""
    person = persons.get(pid)
    if person is None:
        return "?"
    return f"<@{person.discord_id}>" if person.discord_id else person.name


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(CustomsCog(bot))

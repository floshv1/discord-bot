"""Where a betting card lives: a message in a text channel, or a post of its own in a forum.

In a forum the market's `channel_id` is the post (a thread) and `message_id` its starter message,
which has the same id. Everything that posts, finds, edits or removes a card goes through here, so
the rest of the betting code does not care which kind of channel it is talking to.
"""

from __future__ import annotations

from collections.abc import Mapping
from zoneinfo import ZoneInfo

import discord
from loguru import logger

from bot.cogs.betting import service

PARIS = ZoneInfo("Europe/Paris")
TITLE_MAX = 100  # Discord's limit for a post title
# A week, Discord's maximum: fixtures are posted up to 7 days ahead, and button clicks do not
# count as activity, so a shorter forum default would archive a post before its match.
AUTO_ARCHIVE_MINUTES = 10080
FINAL_STATUSES = ("resolved", "void")

# Category → (tag name, emoji). Tags are matched by name, case-insensitively: an admin may change
# the emoji or the colour by hand without the bot creating a duplicate.
TAGS: dict[str, tuple[str, str]] = {
    service.CATEGORY_FOOT: ("Foot", "⚽"),
    service.CATEGORY_LEC: ("LoL EU", "🎮"),
    service.CATEGORY_INTER: ("LoL Inter", "🌍"),
    service.CATEGORY_CUSTOM: ("Perso", "🎲"),
}


# What the bot needs in a forum, with the names Discord shows in French. Creating a post is
# « Envoyer des messages » in a forum; Gérer les fils archives and pins; Gérer les salons makes tags.
REQUIRED = {
    "view_channel": "Voir le salon",
    "read_message_history": "Voir les anciens messages",
    "embed_links": "Intégrer des liens",
    "send_messages": "Créer des posts (Envoyer des messages)",
    "send_messages_in_threads": "Envoyer des messages dans les fils",
    "manage_threads": "Gérer les fils",
    "manage_channels": "Gérer les salons",
}


def missing_permissions(forum: discord.ForumChannel, me) -> list[str]:
    granted = forum.permissions_for(me)
    return [label for flag, label in REQUIRED.items() if not getattr(granted, flag)]


def is_forum(channel: object) -> bool:
    return isinstance(channel, discord.ForumChannel)


def _is_forum_post(channel: object) -> bool:
    return isinstance(channel, discord.Thread) and isinstance(channel.parent, discord.ForumChannel)


def post_title(market: Mapping) -> str:
    if service.category_of_market(market) == service.CATEGORY_CUSTOM:
        title = str(market["competition"])  # a community bet stores its question there
    else:
        when = market["start_time"].astimezone(PARIS).strftime("%d/%m %H:%M")
        title = f"{market['home_name']} vs {market['away_name']} · {when}"
    return title[:TITLE_MAX]


def tag_for(forum: discord.ForumChannel, category: str) -> discord.ForumTag | None:
    name = TAGS.get(category, (None,))[0]
    if name is None:
        return None
    return next((t for t in forum.available_tags if t.name.lower() == name.lower()), None)


async def ensure_tags(forum: discord.ForumChannel) -> list[str]:
    """Create the category tags the forum lacks. Returns the names created."""
    created = []
    for category, (name, emoji) in TAGS.items():
        if tag_for(forum, category) is None:
            await forum.create_tag(name=name, emoji=discord.PartialEmoji(name=emoji))
            created.append(name)
    return created


async def post_card(channel, market: Mapping, *, embed, view) -> tuple[int, int]:
    """Post a card. Returns (channel_id, message_id) to store on the market."""
    if is_forum(channel):
        category = service.category_of_market(market)
        tag = tag_for(channel, category)
        if tag is None:  # deleted by hand: a forum that requires tags would refuse the post
            try:
                await ensure_tags(channel)
                tag = tag_for(channel, category)
            except discord.HTTPException:
                logger.warning("Betting forum: could not recreate the missing tags")
        made = await channel.create_thread(
            name=post_title(market),
            embed=embed,
            view=view,
            applied_tags=[tag] if tag else [],
            auto_archive_duration=AUTO_ARCHIVE_MINUTES,
        )
        return made.thread.id, made.message.id
    message = await channel.send(embed=embed, view=view)
    return channel.id, message.id


async def resolve(client: discord.Client, channel_id: int):
    """The channel or post, even an archived post that fell out of the cache. None if gone."""
    channel = client.get_channel(channel_id)
    if channel is not None:
        return channel
    try:
        return await client.fetch_channel(channel_id)
    except (discord.NotFound, discord.Forbidden):
        return None


async def open_for_edit(channel) -> None:
    """An archived post cannot have its card edited: bring it back first (unless locked by a mod)."""
    if _is_forum_post(channel) and channel.archived and not channel.locked:
        await channel.edit(archived=False)


async def archive(channel) -> None:
    """Settled: out of the forum's default view. Not locked, so a message brings the post back."""
    if _is_forum_post(channel):
        await channel.edit(archived=True, locked=False)


async def delete_card(client: discord.Client, market: Mapping) -> None:
    """Best-effort removal of a card: the whole post in a forum, the message in a text channel."""
    if not (market["channel_id"] and market["message_id"]):
        return
    channel = await resolve(client, market["channel_id"])
    if channel is None:
        return
    try:
        if _is_forum_post(channel):
            await channel.delete()
        else:
            message = await channel.fetch_message(market["message_id"])
            await message.delete()
    except discord.HTTPException:
        logger.debug(f"Card of market {market.get('id')} already gone or not deletable")

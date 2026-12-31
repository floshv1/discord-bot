"""/setup niveaux helpers: the tier roles and the excluded-channel list."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

import discord

from bot.cogs.levels import rules

_MENTION = re.compile(r"<#(\d+)>")


def tier_role_name(tier: int) -> str:
    return f"Niveau {tier}"


def parse_channel_mentions(text: str | None) -> list[int]:
    """Channel ids from "<#1> <#2>", deduplicated, in order."""
    seen: list[int] = []
    for raw in _MENTION.findall(text or ""):
        cid = int(raw)
        if cid not in seen:
            seen.append(cid)
    return seen


async def ensure_tier_roles(guild: Any) -> tuple[dict[int, int], list[str]]:
    """{tier: role id} for "Niveau 10" … "Niveau 100", reusing roles that already exist by name.
    Returns the names of the roles it had to create."""
    by_name = {r.name: r for r in guild.roles}
    ids: dict[int, int] = {}
    created: list[str] = []
    for tier in rules.ROLE_TIERS:
        name = tier_role_name(tier)
        role = by_name.get(name)
        if role is None:
            role = await guild.create_role(
                name=name,
                permissions=discord.Permissions.none(),
                hoist=False,
                mentionable=False,
                reason="/setup niveaux",
            )
            created.append(name)
        ids[tier] = role.id
    return ids, created


def roles_out_of_reach(me: Any, roles: Iterable[Any]) -> list[str]:
    """Roles the bot cannot hand out: Discord only lets it manage roles below its own."""
    top = me.top_role.position
    return [r.name for r in roles if r.position >= top]

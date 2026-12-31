"""Name colours are Discord roles: created by /setup boutique, one worn at a time.

Discord paints a name with the colour of the highest coloured role, so these roles sit right under
the bot's own role, above the level roles. The bot can only hand out roles below its own.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

import discord

from bot.cogs.shop import catalog
from bot.cogs.shop.catalog import RGB
from bot.db.client import get_pool

ROLE_PREFIX = "Couleur · "


class ColorRoleError(Exception):
    """Discord refused the colour role (hierarchy, missing permission, role deleted)."""


def color_entries() -> list[tuple[str, str, RGB]]:
    """(item key, colour name, rgb) for the 8 base colours then the 4 premium ones."""
    base = [(f"color:{slug}", name, rgb) for slug, (name, rgb) in catalog.COLORS.items()]
    premium = [(f"color_premium:{slug}", name, rgb) for slug, (name, rgb) in catalog.PREMIUM_COLORS.items()]
    return base + premium


async def ensure_color_roles(guild: Any, above: Sequence[int] = ()) -> tuple[dict[str, int], list[str]]:
    """{item key: role id}, reusing roles that exist by name and creating the missing ones, then
    moving all of them just under the bot's role — under the custom roles in `above`, whose colour
    must win. Returns the names it had to create."""
    by_name = {r.name: r for r in guild.roles}
    ids: dict[str, int] = {}
    created: list[str] = []
    mine = []
    for key, name, rgb in color_entries():
        role_name = ROLE_PREFIX + name
        role = by_name.get(role_name)
        if role is None:
            role = await guild.create_role(
                name=role_name,
                colour=discord.Colour.from_rgb(*rgb),
                permissions=discord.Permissions.none(),
                hoist=False,
                mentionable=False,
                reason="/setup boutique",
            )
            created.append(role_name)
        ids[key] = role.id
        mine.append(role)
    custom = [r for r in (guild.get_role(i) for i in above) if r is not None]
    top = guild.me.top_role.position
    await guild.edit_role_positions(
        positions={role: max(1, top - 1 - i) for i, role in enumerate([*custom, *mine])}, reason="/setup boutique"
    )
    return ids, created


async def custom_role(guild: Any, member: Any, name: str, colour_hex: str, existing_id: int | None) -> int:
    """Create (or rename and recolour) a member's custom role, just under the bot's role — so above the
    colour roles — and give it to them. Raises discord.HTTPException when Discord refuses."""
    colour = discord.Colour(int(colour_hex.removeprefix("#"), 16))
    role = guild.get_role(existing_id) if existing_id else None
    created = role is None
    if role is None:
        role = await guild.create_role(
            name=name,
            colour=colour,
            permissions=discord.Permissions.none(),
            hoist=False,
            mentionable=False,
            reason="Rôle perso (boutique)",
        )
    else:
        await role.edit(name=name, colour=colour, reason="Rôle perso (boutique)")
    try:
        await guild.edit_role_positions(
            positions={role: max(1, guild.me.top_role.position - 1)}, reason="Rôle perso (boutique)"
        )
        if role not in member.roles:
            await member.add_roles(role, reason="Rôle perso (boutique)")
    except discord.HTTPException:
        if created:  # the request stays pending: a retry must not leave a second « Chevalier » behind
            try:
                await role.delete(reason="Rôle perso : livraison interrompue")
            except discord.HTTPException:
                pass
        raise
    return role.id


async def apply_color(member: Any, key: str | None, role_ids: Mapping[str, int]) -> None:
    """Make `key` the member's only colour role (None: no colour). Raises ColorRoleError."""
    wanted = role_ids.get(key) if key else None
    if key and wanted is None:
        raise ColorRoleError(f"no role configured for {key} (run /setup boutique)")
    colour_ids = set(role_ids.values())
    stale = [r for r in member.roles if r.id in colour_ids and r.id != wanted]
    try:
        if stale:
            await member.remove_roles(*stale, reason="Couleur de pseudo")
        if wanted is not None and all(r.id != wanted for r in member.roles):
            role = member.guild.get_role(wanted)
            if role is None:
                raise ColorRoleError(f"role {wanted} for {key} was deleted (run /setup boutique)")
            await member.add_roles(role, reason="Couleur de pseudo")
    except discord.HTTPException as exc:
        raise ColorRoleError(f"Discord refused the colour role: {exc.status}") from exc


def color_delivery(member: Any, key: str | None, role_ids: Mapping[str, int]):
    """A `deliver` callback for `service.checkout`: the purchase rolls back if the role fails."""

    async def deliver(_conn: Any) -> None:
        await apply_color(member, key, role_ids)

    return deliver


async def get_role_ids(guild_id: int) -> dict[str, int]:
    raw = await get_pool().fetchval("SELECT color_role_ids FROM shop_config WHERE guild_id = $1", guild_id)
    if raw is None:
        return {}
    data = json.loads(raw) if isinstance(raw, str) else dict(raw)
    return {k: int(v) for k, v in data.items()}


async def set_role_ids(guild_id: int, role_ids: Mapping[str, int]) -> None:
    await get_pool().execute(
        """
        INSERT INTO shop_config (guild_id, color_role_ids) VALUES ($1, $2::jsonb)
        ON CONFLICT (guild_id) DO UPDATE SET color_role_ids = EXCLUDED.color_role_ids
        """,
        guild_id,
        json.dumps(dict(role_ids)),
    )

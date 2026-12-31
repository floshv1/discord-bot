"""What the images need to draw members: name, avatar and everything bought in the shop.

Nothing here raises: a style or an avatar that cannot be loaded gives a plain member, never a missing image.
"""

from __future__ import annotations

import asyncio
import unicodedata
from collections import OrderedDict
from collections.abc import Iterable
from typing import Any

from loguru import logger

from bot.cogs.shop import service
from bot.cogs.shop.style import Resolved
from bot.render import core
from bot.render.member import Look

AVATAR_TIMEOUT = 5  # seconds
CACHE_SIZE = 256
# (user id, avatar key, size) → bytes. The key changes with the avatar, so an entry never goes stale.
_avatars: OrderedDict[tuple[int, str, int], bytes] = OrderedDict()


def drawable_name(shown: str, fallback: str) -> str:
    """`shown` as the images can write it: fancy letters made plain, emoji and missing characters dropped.
    `fallback` (the Discord username) when no letter or digit is left, so that nobody is a « ? »."""
    text = core.clean_text(unicodedata.normalize("NFKC", shown))
    text = " ".join("".join(ch for ch in text if core.can_draw(ch)).split())
    return text if any(ch.isalnum() for ch in text) else fallback


def to_look(name: str, avatar: bytes | None, resolved: Resolved | None) -> Look:
    if resolved is None:
        return Look(name, avatar)
    frame = resolved.frame
    return Look(
        name,
        avatar,
        frame_colors=frame.colors if frame else (),
        frame_glow=frame.glow if frame else False,
        frame_effect=frame.effect if frame else None,
        title=resolved.title,
        name_color=resolved.name_color,
    )


async def _avatar(member: Any, size: int) -> bytes | None:
    asset = member.display_avatar
    key = (member.id, asset.key, size)
    if key in _avatars:
        _avatars.move_to_end(key)
        return _avatars[key]
    try:
        data = await asyncio.wait_for(asset.replace(size=size, format="png").read(), AVATAR_TIMEOUT)
    except Exception as err:  # an initial is drawn instead, and the next image tries again
        logger.debug(f"Shop: no avatar for an image ({type(err).__name__})")
        return None
    _avatars[key] = data
    while len(_avatars) > CACHE_SIZE:
        _avatars.popitem(last=False)
    return data


async def member_looks(guild: Any, user_ids: Iterable[int], *, avatar_size: int = 128) -> dict[int, Look]:
    """The look of each of `user_ids` still in `guild`."""
    members = [m for m in (guild.get_member(i) for i in dict.fromkeys(user_ids)) if m is not None]
    if not members:
        return {}
    try:
        styles = await service.looks(guild.id, [m.id for m in members])
    except Exception:
        logger.exception("Shop: could not load the members' style for an image")
        styles = {}
    avatars = await asyncio.gather(*(_avatar(m, avatar_size) for m in members))
    return {
        m.id: to_look(drawable_name(m.display_name, m.name), a, styles.get(m.id))
        for m, a in zip(members, avatars, strict=True)
    }

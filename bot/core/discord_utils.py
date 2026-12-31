from __future__ import annotations

import hashlib
import io
import time
from typing import Any, Literal

import aiohttp
import discord
from loguru import logger

# How long to leave a card alone after Discord has told us, in as many words, to stop editing
# it. `discord.py` only raises a 429 to us after exhausting its own five internal retries, so
# by the time we see one the bucket is thoroughly saturated and another attempt is worse than
# useless.
RATE_LIMIT_BACKOFF = 60.0

# "paused": rate limited, or still waiting after it. "failed": may work later. "refused": will not.
EditOutcome = Literal["edited", "same", "gone", "paused", "failed", "refused"]

# message_id -> fingerprint of what we last successfully rendered there.
_last_render: dict[int, int] = {}
# message_id -> monotonic deadline before which we must not touch it again.
_edit_cooldown: dict[int, float] = {}


async def pin(message: discord.Message) -> None:
    """Pin a bot-posted message, so a panel or board stays reachable once the channel scrolls.

    Everything called these "pinned" — the command descriptions, the docs — but nothing
    ever pinned them. Best-effort: missing Manage Messages, or a channel already at
    Discord's 50-pin cap, must not fail the whole setup.

    Lives here rather than in the setup cog because the betting boards pin themselves on a
    ticker, and setup imports the betting cog — so betting cannot import back from setup.
    """
    try:
        await message.pin()
    except discord.HTTPException as exc:
        logger.warning(f"Could not pin setup message {message.id}: {exc}")


def _fingerprint(embed: discord.Embed, view: discord.ui.View | None) -> int:
    """A stable hash of everything a viewer would actually notice.

    The embed's ``timestamp`` is deliberately excluded. Panels stamp it with "last checked",
    which changes on every single tick and would defeat the whole guard — an idle Palworld
    server would keep paying two edits a minute to re-render an identical card with a newer
    clock on it. Nobody is watching that number move; the API bill for it is real.
    """
    payload = embed.to_dict()
    payload.pop("timestamp", None)
    components = view.to_components() if view is not None else None
    return hash(repr((payload, components)))


async def edit_if_changed(
    message: discord.PartialMessage,
    *,
    label: str,
    embed: discord.Embed,
    view: discord.ui.View | None = discord.utils.MISSING,
    picture: bytes | None = discord.utils.MISSING,
    picture_name: str = "image.png",
) -> bool:
    """Edit a pinned card, but only when it would actually look different.

    Returns ``True`` when a request was issued. Panels are redrawn on a ticker, so the common
    case is a card whose rendering has not moved since the last tick — a progress bar is
    quantised into blocks, and a status card spends most of its life unchanged. Skipping those
    is what keeps a fixed-interval ticker from becoming a PATCH storm on one message id.

    `picture` is the card's attached image: bytes to show it, ``None`` to remove it, left out to
    leave the attachments alone. It counts in the comparison, so the same image is not re-sent.

    Two failure modes are absorbed here so no caller has to think about them:

    - **NotFound** — an admin deleted the card by hand. `/setup status` counts missing
      messages, so swallowing it hides nothing; it just stops a deleted card from taking the
      ticker down on every tick from here on.
    - **429** — back off for ``RATE_LIMIT_BACKOFF`` instead of returning on the next tick to
      be refused again. `discord.ext.tasks` schedules from the *previous scheduled time*, not
      from when the body finished, so a body that overruns its interval re-fires with **zero**
      delay. Combined with an unconditional edit that is a self-sustaining storm that never
      recovers on its own, which is exactly how this bot spent an afternoon hammering one
      message every five and a half seconds.
    """
    outcome = await edit_card(message, label=label, embed=embed, view=view, picture=picture, picture_name=picture_name)
    return outcome == "edited"


def edits_paused(message_id: int) -> bool:
    until = _edit_cooldown.get(message_id)
    return until is not None and time.monotonic() < until


def pause_edits(message_id: int) -> None:
    """Leave a card alone for ``RATE_LIMIT_BACKOFF``."""
    _edit_cooldown[message_id] = time.monotonic() + RATE_LIMIT_BACKOFF


async def edit_card(
    message: discord.PartialMessage,
    *,
    label: str,
    embed: discord.Embed,
    view: discord.ui.View | None = discord.utils.MISSING,
    picture: bytes | None = discord.utils.MISSING,
    picture_name: str = "image.png",
) -> EditOutcome:
    """`edit_if_changed`, saying what happened: for a card that must not stay stale after a failure."""
    now = time.monotonic()
    until = _edit_cooldown.get(message.id)
    if until is not None:
        if now < until:
            return "paused"
        del _edit_cooldown[message.id]

    fingerprint = _fingerprint(embed, None if view is discord.utils.MISSING else view)
    extra: dict[str, Any] = {}
    if picture is not discord.utils.MISSING:
        fingerprint = hash((fingerprint, hashlib.sha1(picture).digest() if picture else None))
        extra["attachments"] = [discord.File(io.BytesIO(picture), filename=picture_name)] if picture else []
    if _last_render.get(message.id) == fingerprint:
        return "same"

    try:
        await message.edit(embed=embed, view=view, **extra)
    except discord.NotFound:
        _last_render.pop(message.id, None)
        logger.debug("{} card {} is gone — re-run its /setup.", label, message.id)
        return "gone"
    except discord.HTTPException as exc:
        if exc.status == 429:
            pause_edits(message.id)
            logger.warning(
                "Rate limited editing the {} card {} — backing off {:.0f}s.",
                label,
                message.id,
                RATE_LIMIT_BACKOFF,
            )
            return "paused"
        logger.warning(f"Could not edit the {label} card {message.id}: {exc}")
        return "failed" if exc.status >= 500 else "refused"
    except (aiohttp.ClientError, TimeoutError) as exc:
        logger.warning(f"Could not reach Discord to edit the {label} card {message.id}: {type(exc).__name__}")
        return "failed"

    # Only recorded on success, so a failed edit is retried rather than assumed applied.
    _last_render[message.id] = fingerprint
    return "edited"


def reset_render_cache() -> None:
    """Forget every cached fingerprint and back-off. For tests.

    The cache is keyed by message id and lives for the process, which is right in production
    (a handful of panels) and wrong in a test suite, where fixtures reuse the same id and one
    test's render would make the next one silently skip its edit and pass without exercising
    anything. `tests/conftest.py` calls this between tests.
    """
    _last_render.clear()
    _edit_cooldown.clear()


async def publish(
    channel: Any,
    message_id: int | None,
    *,
    content: str | None = None,
    embed: discord.Embed | None = None,
    file: discord.File | None = None,
    view: discord.ui.View | None = None,
) -> int:
    """Edit the board in place; post it again if it was deleted. Returns its message id."""
    if message_id:
        try:
            message = await channel.fetch_message(message_id)
            await message.edit(
                content=content,
                embed=embed,
                attachments=[file] if file else discord.utils.MISSING,
                view=view if view is not None else discord.utils.MISSING,
            )
            return message_id
        except discord.NotFound:
            pass
    sent = await channel.send(
        content=content,
        embed=embed if embed is not None else discord.utils.MISSING,
        file=file if file is not None else discord.utils.MISSING,
        view=view if view is not None else discord.utils.MISSING,
    )
    return sent.id

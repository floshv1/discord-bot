"""Requests checked by a moderator: custom title, custom role, featured post (lot 3b).

The price is taken when the member asks (`shop_hold:<id>`), so an accepted request is always paid for;
a refusal or 48 h without an answer gives it back (`shop_refund:request:<id>`). Each decision locks
the request row: two moderators clicking at once make one decision.

The SQL lives in small module functions (`_insert_request`, `_lock_request`, ...) that the tests replace
with an in-memory fake, like `service.py`.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from bot import render
from bot.cogs.shop import catalog, service
from bot.db.client import get_pool

Kind = Literal["title", "role", "feature"]
PARIS = ZoneInfo("Europe/Paris")
EXPIRY = dt.timedelta(hours=48)


@dataclass(frozen=True)
class RequestKind:
    kind: Kind
    name: str
    price: int
    emoji: str
    description: str


KINDS: dict[Kind, RequestKind] = {
    "title": RequestKind("title", "Titre perso", 8000, "✍️", "Ton propre titre (20 caractères), à porter partout."),
    "role": RequestKind(
        "role", "Rôle perso", 15000, "🎨", "Un rôle à ton nom et à ta couleur, au-dessus des couleurs."
    ),
    "feature": RequestKind(
        "feature", "Mise en avant", 1500, "📣", "Ta création publiée dans #vitrine, une fois par semaine."
    ),
}

# Field name → max length, per kind. Optional fields may stay empty.
LIMITS: dict[Kind, dict[str, int]] = {
    "title": {"texte": 20},
    "role": {"nom": 32, "couleur": 7},
    "feature": {"titre": 80, "lien": 200, "texte": 300, "image": 200},
}
REQUIRED: dict[Kind, tuple[str, ...]] = {"title": ("texte",), "role": ("nom", "couleur"), "feature": ("titre",)}
_COLOUR = re.compile(r"#?([0-9a-fA-F]{6})")


class RequestError(ValueError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Request:
    id: int
    guild_id: int
    user_id: int
    kind: Kind
    content: dict[str, str]
    amount: int
    status: str
    expires_at: dt.datetime
    staff_channel_id: int | None = None
    staff_message_id: int | None = None

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> Request:
        content = row["content"]
        return cls(
            id=row["id"],
            guild_id=row["guild_id"],
            user_id=row["user_id"],
            kind=row["kind"],
            content=json.loads(content) if isinstance(content, str) else dict(content),
            amount=row["amount"],
            status=row["status"],
            expires_at=row["expires_at"],
            staff_channel_id=row["staff_channel_id"],
            staff_message_id=row["staff_message_id"],
        )


@dataclass
class Outcome:
    ok: bool
    reason: str = "ok"
    request: Request | None = None
    balance: int | None = None
    detail: str = ""


class _Abort(Exception):
    def __init__(self, outcome: Outcome) -> None:
        super().__init__(outcome.reason)
        self.outcome = outcome


# --- pure rules ----------------------------------------------------------------------------------


def _web_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def clean(kind: Kind, fields: Mapping[str, str]) -> dict[str, str]:
    """The form's fields trimmed and checked. Raises RequestError(reason) on the first bad one."""
    out = {name: " ".join(str(fields.get(name) or "").split()) for name in LIMITS[kind]}
    for name in REQUIRED[kind]:
        if not out[name]:
            raise RequestError("empty")
    if kind == "role":
        match = _COLOUR.fullmatch(out["couleur"])
        if match is None:
            raise RequestError("color")
        out["couleur"] = "#" + match.group(1).lower()
    for name, limit in LIMITS[kind].items():
        if len(out[name]) > limit:
            raise RequestError("length")
    if kind == "title" and render.clean_text(out["texte"]) != out["texte"]:
        raise RequestError("emoji")  # the images cannot draw them: the title would show without them
    if kind == "feature":
        if out["lien"] and not _web_url(out["lien"]):
            raise RequestError("link")
        if out["image"] and not _web_url(out["image"]):
            raise RequestError("image")
    return out


def week_start(now: dt.datetime) -> dt.datetime:
    """Monday 00:00 in Paris of the week holding `now` (one featured post per week)."""
    local = now.astimezone(PARIS)
    monday = local.date() - dt.timedelta(days=local.weekday())
    return dt.datetime.combine(monday, dt.time(), tzinfo=PARIS)


# --- SQL helpers (replaced by fakes in the tests) ---------------------------------------------


async def _insert_request(
    conn: Any,
    guild_id: int,
    user_id: int,
    kind: Kind,
    content: Mapping[str, str],
    amount: int,
    expires_at: dt.datetime,
) -> int:
    return int(
        await conn.fetchval(
            """
        INSERT INTO shop_requests (guild_id, user_id, kind, content, amount, created_at, expires_at)
        VALUES ($1, $2, $3, $4::jsonb, $5, $6, $7) RETURNING id
        """,
            guild_id,
            user_id,
            kind,
            json.dumps(dict(content)),
            amount,
            expires_at - EXPIRY,
            expires_at,
        )
    )


async def _lock_request(conn: Any, request_id: int) -> Request | None:
    row = await conn.fetchrow("SELECT * FROM shop_requests WHERE id = $1 FOR UPDATE", request_id)
    return Request.from_row(row) if row else None


async def _set_status(conn: Any, request_id: int, status: str, moderator_id: int | None, reason: str | None) -> None:
    await conn.execute(
        "UPDATE shop_requests SET status = $2, decided_by = $3, decided_at = NOW(), reason = $4 WHERE id = $1",
        request_id,
        status,
        moderator_id,
        reason,
    )


async def _pending(conn: Any, guild_id: int, user_id: int, kind: Kind) -> bool:
    return bool(
        await conn.fetchval(
            "SELECT 1 FROM shop_requests WHERE guild_id = $1 AND user_id = $2 AND kind = $3 AND status = 'pending'",
            guild_id,
            user_id,
            kind,
        )
    )


async def _weekly(conn: Any, guild_id: int, user_id: int, since: dt.datetime) -> int:
    return await conn.fetchval(  # type: ignore[no-any-return]
        """
        SELECT COUNT(*) FROM shop_requests
        WHERE guild_id = $1 AND user_id = $2 AND kind = 'feature'
          AND status IN ('pending', 'accepted') AND created_at >= $3
        """,
        guild_id,
        user_id,
        since,
    )


async def _due(guild_id: int, now: dt.datetime) -> list[int]:
    rows = await get_pool().fetch(
        "SELECT id FROM shop_requests WHERE guild_id = $1 AND status = 'pending' AND expires_at <= $2 ORDER BY id",
        guild_id,
        now,
    )
    return [r["id"] for r in rows]


async def _save_title(conn: Any, guild_id: int, user_id: int, text: str) -> None:
    await conn.execute(
        """
        INSERT INTO shop_custom_titles (guild_id, user_id, text) VALUES ($1, $2, $3)
        ON CONFLICT (guild_id, user_id) DO UPDATE SET text = EXCLUDED.text
        """,
        guild_id,
        user_id,
        text,
    )


# --- operations ----------------------------------------------------------------------------------


def _now(now: dt.datetime | None) -> dt.datetime:
    return now or dt.datetime.now(dt.UTC)


async def submit(
    guild_id: int, user_id: int, kind: Kind, content: Mapping[str, str], *, now: dt.datetime | None = None
) -> Outcome:
    """Take the price and record the request. `content` comes from `clean`."""
    now = _now(now)
    if not await service._season_open(guild_id):
        return Outcome(False, "closed")
    price = KINDS[kind].price
    try:
        async with service._transaction() as conn:
            balance = await service._lock_balance(conn, guild_id, user_id)
            if await _pending(conn, guild_id, user_id, kind):
                raise _Abort(Outcome(False, "pending", balance=balance))
            if kind == "feature" and await _weekly(conn, guild_id, user_id, week_start(now)):
                raise _Abort(Outcome(False, "weekly", balance=balance))
            if balance < price:
                raise _Abort(Outcome(False, "funds", balance=balance))
            expires_at = now + EXPIRY
            request_id = await _insert_request(conn, guild_id, user_id, kind, content, price, expires_at)
            balance = await service.currency_service.adjust(
                conn, guild_id=guild_id, user_id=user_id, amount=-price, reason=f"shop_hold:{request_id}"
            )
    except _Abort as abort:
        return abort.outcome
    request = Request(request_id, guild_id, user_id, kind, dict(content), price, "pending", expires_at)
    return Outcome(True, request=request, balance=balance)


Deliver = Callable[[Any, Request], Awaitable[None]]


async def accept(request_id: int, moderator_id: int, deliver: Deliver) -> Outcome:
    """Deliver, then mark accepted. A delivery that raises leaves the request pending."""
    try:
        async with service._transaction() as conn:
            request = await _lock_request(conn, request_id)
            if request is None or request.status != "pending":
                raise _Abort(Outcome(False, "decided", request=request))
            try:
                await deliver(conn, request)
            except Exception as exc:
                raise _Abort(Outcome(False, "delivery", request=request, detail=str(exc))) from exc
            await _set_status(conn, request_id, "accepted", moderator_id, None)
    except _Abort as abort:
        return abort.outcome
    return Outcome(True, request=request)


async def _give_back(request_id: int, status: str, moderator_id: int | None, reason: str | None,
                     *, due_by: dt.datetime | None = None) -> Outcome:  # fmt: skip
    try:
        async with service._transaction() as conn:
            request = await _lock_request(conn, request_id)
            if request is None or request.status != "pending" or (due_by and request.expires_at > due_by):
                raise _Abort(Outcome(False, "decided", request=request))
            balance = await service.currency_service.adjust(
                conn,
                guild_id=request.guild_id,
                user_id=request.user_id,
                amount=request.amount,
                reason=f"shop_refund:request:{request_id}",
            )
            await _set_status(conn, request_id, status, moderator_id, reason)
    except _Abort as abort:
        return abort.outcome
    return Outcome(True, request=request, balance=balance)


async def refuse(request_id: int, moderator_id: int, reason: str) -> Outcome:
    return await _give_back(request_id, "refused", moderator_id, reason)


async def expire_due(guild_id: int, *, now: dt.datetime | None = None) -> list[Request]:
    """Refund every request left unanswered past its deadline; the ones refunded now."""
    now = _now(now)
    expired = []
    for request_id in await _due(guild_id, now):
        outcome = await _give_back(request_id, "expired", None, None, due_by=now)
        if outcome.ok and outcome.request is not None:
            expired.append(outcome.request)
    return expired


async def get(request_id: int) -> Request | None:
    row = await get_pool().fetchrow("SELECT * FROM shop_requests WHERE id = $1", request_id)
    return Request.from_row(row) if row else None


async def set_staff_message(request_id: int, channel_id: int, message_id: int) -> None:
    await get_pool().execute(
        "UPDATE shop_requests SET staff_channel_id = $2, staff_message_id = $3 WHERE id = $1",
        request_id,
        channel_id,
        message_id,
    )


# --- what an accepted request leaves behind ----------------------------------------------------


async def store_title(conn: Any, guild_id: int, user_id: int, text: str) -> None:
    """The custom title's text, and the `title:perso` item the first time."""
    await _save_title(conn, guild_id, user_id, text)
    await service._insert_item(conn, guild_id, user_id, catalog.BY_KEY[catalog.CUSTOM_TITLE], None)


async def custom_role_id(guild_id: int, user_id: int) -> int | None:
    return await get_pool().fetchval(
        "SELECT role_id FROM shop_custom_roles WHERE guild_id = $1 AND user_id = $2", guild_id, user_id
    )


async def set_custom_role(conn: Any, guild_id: int, user_id: int, role_id: int) -> None:
    await conn.execute(
        """
        INSERT INTO shop_custom_roles (guild_id, user_id, role_id) VALUES ($1, $2, $3)
        ON CONFLICT (guild_id, user_id) DO UPDATE SET role_id = EXCLUDED.role_id
        """,
        guild_id,
        user_id,
        role_id,
    )


async def drop_custom_role(guild_id: int, user_id: int) -> int | None:
    """Forget a member's custom role; its id, to delete it on Discord."""
    return await get_pool().fetchval(
        "DELETE FROM shop_custom_roles WHERE guild_id = $1 AND user_id = $2 RETURNING role_id", guild_id, user_id
    )


async def custom_role_ids(guild_id: int) -> list[int]:
    rows = await get_pool().fetch("SELECT role_id FROM shop_custom_roles WHERE guild_id = $1", guild_id)
    return [r["role_id"] for r in rows]

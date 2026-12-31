"""Shop storage: inventory, the cart checkout and the equipped profile style.

A checkout is one transaction: lock the payer's wallet, re-read what the target owns, debit one
ledger line per item, insert the inventory rows, then run the optional delivery (a colour role).
Anything that fails inside rolls the whole cart back, so nothing is ever paid for and not delivered.
The few SQL helpers are module functions (`_lock_balance`, `_owned_rows`, `_insert_item`) so the
tests can swap them for an in-memory fake and exercise the real checkout logic.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from typing import Any, Literal

import asyncpg

from bot.cogs.achievements import service as achievements
from bot.cogs.currency import service as currency_service
from bot.cogs.levels import service as levels_service
from bot.cogs.shop import catalog
from bot.cogs.shop.catalog import Item
from bot.cogs.shop.style import ProfileStyle, Resolved, resolve
from bot.db.client import get_pool

HOUSE_USER_ID = currency_service.HOUSE_USER_ID
BASE_BADGE_SLOTS = 3

Reason = Literal["ok", "funds", "owned", "requires", "stack", "closed", "invalid", "delivery", "unavailable"]
Deliver = Callable[[Any], Awaitable[None]]


@dataclass
class CheckoutResult:
    ok: bool
    reason: Reason
    total: int = 0
    balance: int = 0
    items: list[str] = field(default_factory=list)  # the items concerned (refused ones, or bought)


class _Abort(Exception):
    def __init__(self, result: CheckoutResult) -> None:
        super().__init__(result.reason)
        self.result = result


# --- SQL helpers (replaced by fakes in the tests) ---------------------------------------------


@asynccontextmanager
async def _pool_transaction():
    async with get_pool().acquire() as conn, conn.transaction():
        yield conn


def _transaction():
    return _pool_transaction()


async def _lock_balance(conn: asyncpg.Connection, guild_id: int, user_id: int) -> int:
    return await currency_service.get_balance_locked(conn, guild_id=guild_id, user_id=user_id)


async def _owned_rows(conn: asyncpg.Connection, guild_id: int, user_id: int) -> dict[str, int]:
    rows = await conn.fetch(
        "SELECT item_key, quantity FROM shop_inventory WHERE guild_id = $1 AND user_id = $2", guild_id, user_id
    )
    return {r["item_key"]: r["quantity"] for r in rows}


async def _insert_item(
    conn: asyncpg.Connection, guild_id: int, user_id: int, item: Item, gifted_by: int | None
) -> bool:
    """Deliver one item. False when it cannot be: already owned, or a full stack."""
    if item.kind == "permanent":
        row = await conn.fetchval(
            """
            INSERT INTO shop_inventory (guild_id, user_id, item_key, quantity, gifted_by)
            VALUES ($1, $2, $3, 1, $4) ON CONFLICT DO NOTHING RETURNING 1
            """,
            guild_id,
            user_id,
            item.key,
            gifted_by,
        )
        return row is not None
    row = await conn.fetchval(
        """
        INSERT INTO shop_inventory (guild_id, user_id, item_key, quantity, gifted_by)
        VALUES ($1, $2, $3, 1, $4)
        ON CONFLICT (guild_id, user_id, item_key) DO UPDATE
            SET quantity = shop_inventory.quantity + 1
            WHERE shop_inventory.quantity < $5
        RETURNING quantity
        """,
        guild_id,
        user_id,
        item.key,
        gifted_by,
        item.max_stack,
    )
    return row is not None


async def _season_open(guild_id: int) -> bool:
    return await levels_service.active_season(guild_id) is not None


# --- pure rules ----------------------------------------------------------------------------------


expand = catalog.expand


def validate(items: list[Item], owned: Mapping[str, int]) -> CheckoutResult | None:
    """Why this cart cannot go to someone owning `owned`, or None if it can."""
    have = dict(owned)
    for item in items:
        if item.on_request:  # a custom title is asked for, then checked by a moderator
            return CheckoutResult(False, "request", items=[item.key])
        if item.kind == "permanent" and have.get(item.key):
            return CheckoutResult(False, "owned", items=[item.key])
        if item.category == "pack" and any(have.get(granted) for granted in item.grants):
            # A pack is sold whole: owning one of its pieces means buying the others one by one.
            return CheckoutResult(False, "owned", items=[item.key])
        if item.kind == "consumable" and have.get(item.key, 0) >= item.max_stack:
            return CheckoutResult(False, "stack", items=[item.key])
        needed = catalog.requires(item)
        if needed and not have.get(needed):
            return CheckoutResult(False, "requires", items=[item.key])
        have[item.key] = have.get(item.key, 0) + 1
        for granted in item.grants:
            have.setdefault(granted, 1)
    return None


def badge_slots(owned: Mapping[str, int]) -> int:
    return BASE_BADGE_SLOTS + sum(1 for key in ("badge_slot:4", "badge_slot:5") if owned.get(key))


def check_style(style: ProfileStyle, owned: Mapping[str, int], collection: Iterable[str]) -> None:
    """Raise ValueError if the style wears something the member does not have."""
    for key in (style.frame, style.title, style.color):
        if key and not owned.get(key):
            raise ValueError(f"non possédé : {key}")
    if style.background:
        if style.background.startswith("splash:"):
            if style.background.removeprefix("splash:") not in set(collection):
                raise ValueError(f"champion pas dans la collection : {style.background}")
        elif not owned.get(style.background):
            raise ValueError(f"non possédé : {style.background}")
    if style.accent and not owned.get("accent"):
        raise ValueError("couleur d'accent non débloquée")
    if len(style.badges) > badge_slots(owned):
        raise ValueError("trop de badges pour tes emplacements")


# --- operations ----------------------------------------------------------------------------------


async def checkout(
    guild_id: int,
    user_id: int,
    keys: list[str],
    *,
    recipient_id: int | None = None,
    deliver: Deliver | None = None,
) -> CheckoutResult:
    """Buy every item of `keys` at once, for oneself or for `recipient_id`."""
    target = recipient_id if recipient_id is not None else user_id
    keys = list(dict.fromkeys(keys))
    items = [catalog.BY_KEY.get(k) for k in keys]
    unknown = [k for k, item in zip(keys, items, strict=True) if item is None]
    if not keys or unknown or HOUSE_USER_ID in (user_id, target) or recipient_id == user_id:
        return CheckoutResult(False, "invalid", items=unknown)
    cart = [item for item in items if item is not None]
    total = sum(item.price for item in cart)
    if not await _season_open(guild_id):
        return CheckoutResult(False, "closed", total=total)
    today = catalog.paris_today()
    if any(not catalog.on_sale(item, today) for item in cart):  # a limited edition out of its window
        return CheckoutResult(False, "unavailable", total=total)
    try:
        async with _transaction() as conn:
            balance = await _lock_balance(conn, guild_id, user_id)
            refused = validate(cart, expand(await _owned_rows(conn, guild_id, target)))
            if refused is not None:
                refused.total, refused.balance = total, balance
                raise _Abort(refused)
            if balance < total:
                raise _Abort(CheckoutResult(False, "funds", total=total, balance=balance))
            for item in cart:
                reason = f"shop:{item.key}" if recipient_id is None else f"shop_gift:{item.key}:{target}"
                balance = await currency_service.adjust(
                    conn, guild_id=guild_id, user_id=user_id, amount=-item.price, reason=reason
                )
                if not await _insert_item(conn, guild_id, target, item, user_id if recipient_id else None):
                    # Lost a race with another buyer for the same target since the read above.
                    raise _Abort(CheckoutResult(False, "owned", total=total, items=[item.key]))
            if deliver is not None:
                try:
                    await deliver(conn)
                except Exception as exc:
                    raise _Abort(CheckoutResult(False, "delivery", total=total)) from exc
    except _Abort as abort:
        return abort.result
    achievements.poke(guild_id, user_id)  # « Premier achat »
    return CheckoutResult(True, "ok", total=total, balance=balance, items=keys)


async def consume(conn: asyncpg.Connection, guild_id: int, user_id: int, key: str) -> bool:
    """Use one of a consumable inside the caller's transaction. False if there is none left."""
    left = await conn.fetchval(
        """
        UPDATE shop_inventory SET quantity = quantity - 1
        WHERE guild_id = $1 AND user_id = $2 AND item_key = $3 AND quantity > 0
        RETURNING quantity
        """,
        guild_id,
        user_id,
        key,
    )
    return left is not None


async def owned(guild_id: int, user_id: int) -> dict[str, int]:
    async with _transaction() as conn:
        return expand(await _owned_rows(conn, guild_id, user_id))


async def collection(guild_id: int, user_id: int) -> list[str]:
    """Champion ids of the member's LoLdle collection, most recent first."""
    rows = await get_pool().fetch(
        "SELECT champion_id FROM loldle_collection WHERE guild_id = $1 AND user_id = $2 ORDER BY first_day DESC",
        guild_id,
        user_id,
    )
    return [r["champion_id"] for r in rows]


async def get_style(guild_id: int, user_id: int) -> ProfileStyle:
    pool = get_pool()
    row = await pool.fetchrow(
        "SELECT background, frame, title, color, accent, badges FROM profile_style"
        " WHERE guild_id = $1 AND user_id = $2",
        guild_id,
        user_id,
    )
    custom = await pool.fetchval(
        "SELECT text FROM shop_custom_titles WHERE guild_id = $1 AND user_id = $2", guild_id, user_id
    )
    if row is None:
        return ProfileStyle(custom_title=custom)
    return ProfileStyle(
        custom_title=custom,
        background=row["background"],
        frame=row["frame"],
        title=row["title"],
        color=row["color"],
        accent=row["accent"],
        badges=tuple(row["badges"] or ()),
    )


async def looks(guild_id: int, user_ids: Iterable[int]) -> dict[int, Resolved]:
    """What each member wears (title, frame, colours), for the images that show several members.
    A member with no style is left out: callers fall back to the plain look."""
    ids = list(dict.fromkeys(user_ids))
    if not ids:
        return {}
    rows = await get_pool().fetch(
        "SELECT s.user_id, s.background, s.frame, s.title, s.color, s.accent, s.badges, t.text AS custom_title"
        " FROM profile_style s LEFT JOIN shop_custom_titles t ON t.guild_id = s.guild_id AND t.user_id = s.user_id"
        " WHERE s.guild_id = $1 AND s.user_id = ANY($2::BIGINT[])",
        guild_id,
        ids,
    )
    return {
        r["user_id"]: resolve(
            ProfileStyle(
                background=r["background"],
                frame=r["frame"],
                title=r["title"],
                color=r["color"],
                accent=r["accent"],
                badges=tuple(r["badges"] or ()),
                custom_title=r.get("custom_title"),
            )
        )
        for r in rows
    }


async def set_style(guild_id: int, user_id: int, style: ProfileStyle, *, conn: Any = None) -> None:
    """Equip `style`. Raises ValueError if it wears something not owned."""
    check_style(style, await owned(guild_id, user_id), await collection(guild_id, user_id))
    await _store_style(guild_id, user_id, style, conn=conn)


async def _store_style(guild_id: int, user_id: int, style: ProfileStyle, *, conn: Any = None) -> None:
    sql = """
        INSERT INTO profile_style (guild_id, user_id, background, frame, title, color, accent, badges)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
        ON CONFLICT (guild_id, user_id) DO UPDATE SET
            background = EXCLUDED.background, frame = EXCLUDED.frame, title = EXCLUDED.title,
            color = EXCLUDED.color, accent = EXCLUDED.accent, badges = EXCLUDED.badges
    """
    args = (
        guild_id,
        user_id,
        style.background,
        style.frame,
        style.title,
        style.color,
        style.accent,
        list(style.badges),
    )
    await (conn or get_pool()).execute(sql, *args)


# --- /boutique-admin -----------------------------------------------------------------------------


async def _remove_item(conn: asyncpg.Connection, guild_id: int, user_id: int, key: str) -> bool:
    """Take one back. A permanent item's row goes, so that it can be bought or given again."""
    item = catalog.BY_KEY[key]
    if item.kind == "permanent":
        sql = "DELETE FROM shop_inventory WHERE guild_id = $1 AND user_id = $2 AND item_key = $3 RETURNING 1"
    else:
        sql = """
            UPDATE shop_inventory SET quantity = quantity - 1
            WHERE guild_id = $1 AND user_id = $2 AND item_key = $3 AND quantity > 0 RETURNING 1
        """
    return await conn.fetchval(sql, guild_id, user_id, key) is not None


def _without(style: ProfileStyle, key: str) -> ProfileStyle:
    """The style once `key` is gone: whatever it dressed is taken off."""
    changes: dict[str, Any] = {}
    item = catalog.BY_KEY.get(key)
    gone = {key, *(item.grants if item and item.category == "pack" else ())}  # a pack takes its pieces with it
    for slot in ("background", "frame", "title"):
        if getattr(style, slot) in gone:
            changes[slot] = None
    if key.startswith("color") and style.color:  # colours grant each other: take the worn one off
        changes["color"] = None
    if key == "accent" and style.accent:
        changes["accent"] = None
    return replace(style, **changes) if changes else style


async def _take_back(guild_id: int, user_id: int, key: str, *, refund: bool) -> bool:
    item = catalog.BY_KEY.get(key)
    if item is None:
        return False
    async with _transaction() as conn:
        await _lock_balance(conn, guild_id, user_id)
        if not await _remove_item(conn, guild_id, user_id, key):
            return False
        if refund:
            await currency_service.adjust(
                conn, guild_id=guild_id, user_id=user_id, amount=item.price, reason=f"shop_refund:{key}"
            )
    style = await get_style(guild_id, user_id)
    stripped = _without(style, key)
    if stripped != style:
        await _store_style(guild_id, user_id, stripped)
    return True


async def admin_grant(guild_id: int, user_id: int, key: str) -> bool:
    """Give an item for free (moderation, a contest prize). False: unknown, or already owned."""
    item = catalog.BY_KEY.get(key)
    if item is None or user_id == HOUSE_USER_ID:
        return False
    async with _transaction() as conn:
        return await _insert_item(conn, guild_id, user_id, item, None)


async def admin_remove(guild_id: int, user_id: int, key: str) -> bool:
    return await _take_back(guild_id, user_id, key, refund=False)


async def refund(guild_id: int, user_id: int, key: str) -> int | None:
    """Take the item back and credit its price. None when the member does not have it."""
    if not await _take_back(guild_id, user_id, key, refund=True):
        return None
    return catalog.BY_KEY[key].price


# --- /donner ---------------------------------------------------------------------------------------

GIFT_MIN = 100
GIFT_DAILY_MAX = 5_000
GIFT_TAX = 0.05

GiftReason = Literal["ok", "minimum", "cap", "funds", "invalid", "closed"]


@dataclass
class GiftResult:
    ok: bool
    reason: GiftReason
    tax: int = 0
    balance: int = 0
    left_today: int = 0


def gift_tax(amount: int) -> int:
    """5 % for the bank, rounded up: a gift is never tax-free."""
    return -(-amount * 5 // 100)


async def _gifted_today(conn: asyncpg.Connection, guild_id: int, user_id: int) -> int:
    """Coins given today (Paris day), tax excluded."""
    total = await conn.fetchval(
        r"""
        SELECT COALESCE(-SUM(amount), 0) FROM currency_transactions
        WHERE guild_id = $1 AND user_id = $2 AND reason LIKE 'gift\_out:%'
          AND created_at >= date_trunc('day', NOW() AT TIME ZONE 'Europe/Paris') AT TIME ZONE 'Europe/Paris'
        """,
        guild_id,
        user_id,
    )
    return int(total or 0)


async def give(guild_id: int, from_id: int, to_id: int, amount: int) -> GiftResult:
    """Give `amount` coins; the giver also pays the tax, which goes to the bank."""
    if from_id == to_id or HOUSE_USER_ID in (from_id, to_id):
        return GiftResult(False, "invalid")
    if amount < GIFT_MIN:
        return GiftResult(False, "minimum")
    if not await _season_open(guild_id):
        return GiftResult(False, "closed")
    tax = gift_tax(amount)
    async with _transaction() as conn:
        # Both wallets, always in id order: two members giving to each other at once cannot deadlock.
        balances = {}
        for uid in sorted((from_id, to_id)):
            balances[uid] = await _lock_balance(conn, guild_id, uid)
        left = GIFT_DAILY_MAX - await _gifted_today(conn, guild_id, from_id)
        if amount > left:
            return GiftResult(False, "cap", tax=tax, balance=balances[from_id], left_today=max(0, left))
        if balances[from_id] < amount + tax:
            return GiftResult(False, "funds", tax=tax, balance=balances[from_id], left_today=left)
        await currency_service.adjust(
            conn, guild_id=guild_id, user_id=from_id, amount=-amount, reason=f"gift_out:{to_id}"
        )
        balance = await currency_service.adjust(
            conn, guild_id=guild_id, user_id=from_id, amount=-tax, reason="gift_tax"
        )
        await currency_service.adjust(
            conn, guild_id=guild_id, user_id=to_id, amount=amount, reason=f"gift_in:{from_id}"
        )
        await currency_service.adjust(conn, guild_id=guild_id, user_id=HOUSE_USER_ID, amount=tax, reason="gift_tax")
    achievements.poke(guild_id, from_id)  # « Mécène »
    return GiftResult(True, "ok", tax=tax, balance=balance, left_today=left - amount)

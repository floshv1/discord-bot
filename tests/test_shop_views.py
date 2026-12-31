from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.cogs.shop import catalog, fitting
from bot.cogs.shop.service import CheckoutResult
from bot.cogs.shop.style import ProfileStyle
from bot.cogs.shop.views import FittingRoomView, ShopView


def _interaction(user_id=1):
    i = MagicMock()
    i.user = SimpleNamespace(id=user_id)
    i.response.edit_message = AsyncMock()
    i.response.send_message = AsyncMock()
    i.response.defer = AsyncMock()
    i.response.is_done = MagicMock(return_value=False)
    i.edit_original_response = AsyncMock()
    i.followup.send = AsyncMock()
    return i


# --- pure helpers ----------------------------------------------------------------------------------


def test_summary_lists_owned_and_to_buy_with_total():
    trial = ProfileStyle(background="bg:ocean", frame="frame:neon", title="title:stratege", accent="accent:menthe")
    s = fitting.summarize(trial, {"bg:ocean": 1})
    assert [i.key for i in s.buy] == ["frame:neon", "title:stratege", "accent"]
    assert s.total == 3000 + 1000 + 800
    assert s.kept == ["Fond Océan"]
    text = fitting.summary_text(s, balance=5200)
    assert "Cadre Néon 3 000" in text and "Titre Stratège 1 000" in text
    assert "Fond Océan" in text and "4 800 🪙" in text and "solde 5 200" in text
    assert "manque 800" in fitting.summary_text(s, balance=4000)


def test_a_granted_colour_counts_as_owned():
    s = fitting.summarize(ProfileStyle(color="color:rose"), {"color:menthe": 1})
    assert s.buy == [] and s.kept == ["Couleur Rose"]


def test_splash_backgrounds_are_free():
    assert fitting.summarize(ProfileStyle(background="splash:Ahri"), {}).buy == []


def test_page_shows_five_items_and_greys_what_is_unaffordable():
    items, pages = fitting.page_items("titre", 0)
    assert len(items) == 5 and pages == 3
    assert fitting.page_items("titre", 2)[0][-1].key == "title:main_yasuo"
    frame = catalog.BY_KEY["frame:neon"]
    assert fitting.button_state(frame, {}, balance=2999) == ("3 000 🪙", True)
    assert fitting.button_state(frame, {}, balance=3000) == ("3 000 🪙", False)
    assert fitting.button_state(frame, {"frame:neon": 1}, balance=99_999) == ("Possédé", True)
    freeze = catalog.BY_KEY["streak_freeze"]
    assert fitting.button_state(freeze, {"streak_freeze": 3}, balance=99_999) == ("Réserve pleine", True)
    assert fitting.button_state(catalog.BY_KEY["badge_slot:5"], {}, balance=99_999)[1] is True


def test_edit_profile_offers_only_owned_items():
    owned = {"frame:neon": 1}
    values = [v for _, v, _ in fitting.slot_options("frame", owned, [], None, owned_only=True)]
    assert values == [fitting.NONE, "frame:neon"]
    shop = fitting.slot_options("frame", owned, [], None, owned_only=False)
    assert len(shop) == 1 + len([s for s in catalog.FRAMES if s not in catalog.EDITIONS])  # editions: off sale today
    assert any("possédé" in label for label, v, _ in shop if v == "frame:neon")
    assert any("3 000 🪙" in label for label, v, _ in shop if v == "frame:dore")


def test_background_options_list_recent_splashes_within_discord_limits():
    collection = [f"Champ{i}" for i in range(40)]
    opts = fitting.slot_options("background", {}, collection, None, owned_only=False)
    assert len(opts) <= 25
    assert opts[-1][1] == fitting.OTHER_CHAMPION
    assert sum(1 for _, v, _ in opts if v.startswith("splash:")) == 15


def test_gift_skips_items_the_recipient_already_has():
    trial = ProfileStyle(frame="frame:neon", title="title:stratege")
    assert fitting.gift_keys(trial, {"frame:neon": 1}) == ["title:stratege"]


def test_render_is_rate_limited():
    limit = fitting.RenderLimiter(3.0)
    assert limit.wait(1, now=100.0) == 0
    assert limit.wait(1, now=101.0) == pytest.approx(2.0)
    assert limit.wait(2, now=101.0) == 0
    assert limit.wait(1, now=103.1) == 0


# --- fitting room view -----------------------------------------------------------------------------


def _room(owned=None, balance=10_000, owned_only=False, every=0):
    actions = SimpleNamespace(
        render=AsyncMock(return_value=b"png"),
        buy=AsyncMock(return_value=CheckoutResult(True, "ok", total=3000, balance=7000)),
        apply=AsyncMock(),
        gift=AsyncMock(return_value=CheckoutResult(True, "ok", total=3000)),
    )
    state = fitting.FittingState(trial=ProfileStyle(), owned=dict(owned or {}), collection=[], balance=balance)
    view = FittingRoomView(
        owner_id=1, state=state, actions=actions, owned_only=owned_only, limiter=fitting.RenderLimiter(every)
    )
    return view, actions


async def test_trying_items_debits_nothing():
    view, actions = _room()
    await view.on_select(_interaction(), "frame", "frame:neon")
    await view.on_select(_interaction(), "title", "title:stratege")
    assert view.state.trial.frame == "frame:neon" and view.state.trial.title == "title:stratege"
    actions.buy.assert_not_awaited()
    actions.apply.assert_not_awaited()


async def test_buy_all_calls_checkout_with_only_missing_items_then_applies():
    view, actions = _room(owned={"bg:ocean": 1})
    await view.on_select(_interaction(), "background", "bg:ocean")
    await view.on_select(_interaction(), "frame", "frame:neon")
    await view.on_buy(_interaction())
    assert actions.buy.await_args.args[0] == ["frame:neon"]
    applied = actions.apply.await_args.args[0]
    assert applied.background == "bg:ocean" and applied.frame == "frame:neon"
    assert view.state.owned.get("frame:neon") and view.state.balance == 7000


async def test_failed_purchase_applies_nothing():
    view, actions = _room()
    actions.buy.return_value = CheckoutResult(False, "funds", total=3000, balance=10)
    await view.on_select(_interaction(), "frame", "frame:neon")
    i = _interaction()
    await view.on_buy(i)
    actions.apply.assert_not_awaited()


async def test_apply_is_disabled_until_everything_is_owned():
    view, _ = _room(owned={"frame:neon": 1})
    await view.on_select(_interaction(), "title", "title:stratege")
    assert view.apply_button.disabled and not view.buy_button.disabled
    await view.on_select(_interaction(), "title", fitting.NONE)
    await view.on_select(_interaction(), "frame", "frame:neon")
    assert not view.apply_button.disabled and view.buy_button.disabled


async def test_preview_renders_then_is_rate_limited():
    view, actions = _room(every=3)
    await view.on_preview(_interaction())
    second = _interaction()
    await view.on_preview(second)
    assert actions.render.await_count == 1
    assert "Doucement" in second.response.send_message.await_args.args[0]


async def test_only_the_owner_can_use_the_room():
    view, _ = _room()
    stranger = _interaction(user_id=99)
    assert await view.interaction_check(stranger) is False


async def test_gift_sends_only_what_the_recipient_lacks():
    view, actions = _room()
    await view.on_select(_interaction(), "frame", "frame:neon")
    await view.on_gift(_interaction(), recipient_id=2)
    assert actions.gift.await_args.args[0] == 2


# --- catalogue view and cog ------------------------------------------------------------------------


async def test_shop_view_lists_five_priced_items():
    view = ShopView(owner_id=1, owned={}, balance=1500, open_fitting=AsyncMock(), buy=AsyncMock())
    buttons = [
        b for b in view.walk_children() if isinstance(b, discord.ui.Button) and b.custom_id and "item:" in b.custom_id
    ]
    assert len(buttons) == 5
    assert all(b.disabled for b in buttons)  # colours cost 2 000, the member has 1 500


async def test_shop_closed_without_a_season():
    from bot.cogs.shop import cog as shop_cog

    cog = shop_cog.ShopCog(MagicMock())
    i = _interaction()
    with patch.object(shop_cog.levels_service, "active_season", AsyncMock(return_value=None)):
        await cog.shop.callback(cog, i)
    assert "grande mise à jour" in i.response.send_message.await_args.args[0]


async def test_edit_profile_has_a_badge_menu_bounded_by_the_slots():
    view, actions = _room(owned_only=True)
    view.state.badge_options = [
        ("Bavard", "achievement:bavard"),
        ("Oracle", "achievement:oracle"),
        ("Saison 1", "season:1"),
        ("Podium", "achievement:podium"),
    ]
    view.state.badge_slots = 3
    view._build()
    menu = next(
        c for c in view.walk_children() if isinstance(c, discord.ui.Select) and c.placeholder.startswith("Badges")
    )
    assert menu.max_values == 3 and menu.min_values == 0
    await view.on_badges(_interaction(), ["season:1", "achievement:bavard"])
    assert view.state.trial.badges == ("season:1", "achievement:bavard")
    room, _ = _room()
    room.state.badge_options = view.state.badge_options
    room._build()
    assert not any(
        isinstance(c, discord.ui.Select) and c.placeholder.startswith("Badges") for c in room.walk_children()
    )


async def test_apply_refuses_a_badge_not_earned():
    from bot.cogs.shop import cog as shop_cog

    bot = MagicMock()
    achievements = MagicMock()
    achievements.badge_options = AsyncMock(return_value=[("Bavard", "achievement:bavard")])
    bot.cogs = {"AchievementsCog": achievements}
    c = shop_cog.ShopCog(bot)
    guild, member = SimpleNamespace(id=1), SimpleNamespace(id=2)
    actions = c.actions(guild, member)
    with (
        patch.object(shop_cog.service, "get_style", AsyncMock(return_value=ProfileStyle())),
        patch.object(shop_cog.service, "set_style", AsyncMock()) as set_style,
    ):
        with pytest.raises(ValueError):
            await actions.apply(ProfileStyle(badges=("achievement:oracle",)))
        set_style.assert_not_awaited()
        await actions.apply(ProfileStyle(badges=("achievement:bavard",)))
    set_style.assert_awaited_once()

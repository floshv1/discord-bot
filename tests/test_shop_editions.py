"""Limited editions: seasonal cosmetics on sale in a Paris-date window, kept forever once bought."""

import datetime as dt
from unittest.mock import patch

from bot.cogs.shop import catalog, fitting, service
from bot.cogs.shop.style import ProfileStyle, resolve


def test_lol2027_edition_items_and_prices():
    keys = {i.key: i.price for i in catalog.edition_items("lol2027")}
    assert keys == {"frame:lol2027": 3500, "bg:lol2027": 2000, "title:lol2027": 1500, "pack:lol2027": 6000}
    assert catalog.BY_KEY["pack:lol2027"].grants == ("frame:lol2027", "bg:lol2027", "title:lol2027")
    assert catalog.EDITIONS["lol2027"].name == "Nouvelle saison LoL 2027"


def test_on_sale_bounds_are_paris_dates():
    frame = catalog.BY_KEY["frame:lol2027"]
    assert not catalog.on_sale(frame, dt.date(2027, 1, 14))
    assert catalog.on_sale(frame, dt.date(2027, 1, 15)) and catalog.on_sale(frame, dt.date(2027, 1, 29))
    assert not catalog.on_sale(frame, dt.date(2027, 1, 30))
    assert catalog.on_sale(catalog.BY_KEY["frame:neon"], dt.date(2030, 1, 1))  # not an edition
    # 29/01 23:30 UTC is already 30/01 in Paris
    with patch.object(catalog, "_now", return_value=dt.datetime(2027, 1, 29, 23, 30, tzinfo=dt.UTC)):
        assert catalog.paris_today() == dt.date(2027, 1, 30)


def test_open_edition():
    assert catalog.open_edition(dt.date(2027, 1, 20)).key == "lol2027"
    assert catalog.open_edition(dt.date(2027, 3, 1)) is None


def test_edition_items_resolve_on_the_profile():
    look = resolve(ProfileStyle(frame="frame:lol2027", background="bg:lol2027", title="title:lol2027"))
    assert look.frame.glow and look.title == "Saison 2027" and look.splash_champion is None


def test_pack_refused_when_a_piece_is_owned():
    pack = catalog.BY_KEY["pack:lol2027"]
    assert service.validate([pack], {"title:lol2027": 1}).reason == "owned"
    assert service.validate([pack], {}) is None


def test_piece_owned_through_pack():
    owned = catalog.expand({"pack:lol2027": 1})
    assert owned["frame:lol2027"] == 1
    assert service.validate([catalog.BY_KEY["frame:lol2027"]], owned).reason == "owned"


def test_generic_lists_do_not_sell_editions_at_normal_prices():
    assert catalog.BY_KEY["title:lol2027"].price == 1500 and catalog.BY_KEY["title:lol2027"].edition == "lol2027"
    assert all(i.edition is None for i in catalog.ITEMS if i.key in ("title:stratege", "frame:neon"))
    assert fitting  # imported for the next task


# --- task 2: the shop respects the windows ---------------------------------------------------


def test_edition_category_only_while_open():
    items, _ = fitting.page_items("edition", 0, dt.date(2027, 1, 20))
    assert [i.key for i in items] == ["frame:lol2027", "bg:lol2027", "title:lol2027", "pack:lol2027"]
    assert fitting.page_items("edition", 0, dt.date(2027, 3, 1))[0] == []
    assert "frame:lol2027" not in [i.key for i in fitting.page_items("cadre", 0, dt.date(2027, 3, 1))[0]]
    assert "frame:lol2027" in [i.key for i in fitting.page_items("cadre", 1, dt.date(2027, 1, 20))[0]]


def _values(slot, owned, today, collection=()):
    return [v for _, v, _ in fitting.slot_options(slot, owned, list(collection), None, owned_only=False, today=today)]


def test_owned_edition_stays_wearable_after_its_window():
    assert "frame:lol2027" in _values("frame", {"frame:lol2027": 1}, dt.date(2027, 6, 1))
    assert "frame:lol2027" in _values("frame", {"pack:lol2027": 1}, dt.date(2027, 6, 1))  # through the pack
    assert "frame:lol2027" not in _values("frame", {}, dt.date(2027, 6, 1))
    assert "frame:lol2027" in _values("frame", {}, dt.date(2027, 1, 20))


def test_background_menu_stays_within_discord_limits_during_an_edition():
    values = _values("background", {}, dt.date(2027, 1, 20), [f"Champ{i}" for i in range(40)])
    assert len(values) <= fitting.MAX_OPTIONS and values[-1] == fitting.OTHER_CHAMPION
    assert "bg:lol2027" in values


def _menu(today):
    from unittest.mock import AsyncMock

    from bot.cogs.shop.views import ShopView

    with patch.object(catalog, "paris_today", return_value=today):
        view = ShopView(owner_id=1, owned={}, balance=0, open_fitting=AsyncMock(), buy=AsyncMock())
    select = next(c for c in view.walk_children() if hasattr(c, "options"))
    return [o.value for o in select.options], [o.label for o in select.options]


def test_shop_menu_offers_the_edition_only_while_open():
    values, labels = _menu(dt.date(2027, 1, 20))
    assert values[0] == "edition" and "29/01" in labels[0] and "pack" not in values
    values, _ = _menu(dt.date(2027, 3, 1))
    assert "edition" not in values and "pack" not in values


# --- final review fixes ---------------------------------------------------------------------------


def test_taking_back_a_pack_undresses_its_pieces():
    worn = ProfileStyle(frame="frame:lol2027", background="bg:lol2027", title="title:lol2027")
    bare = service._without(worn, "pack:lol2027")
    assert (bare.frame, bare.background, bare.title) == (None, None, None)

import pytest

from bot.cogs.shop import catalog

GOLD = (232, 185, 49)
DISCORD_DARK = (0x31, 0x33, 0x38)


def _luminance(rgb: tuple[int, int, int]) -> float:
    def channel(v: int) -> float:
        c = v / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_every_key_is_unique_and_prefixed_by_its_category():
    keys = [item.key for item in catalog.ITEMS]
    assert len(keys) == len(set(keys))
    assert set(catalog.BY_KEY) == set(keys)
    for item in catalog.ITEMS:
        prefix = item.key.split(":")[0]
        assert catalog.PREFIX_CATEGORY[prefix] == item.category, item.key


@pytest.mark.parametrize(
    ("prefix", "price", "count"),
    [
        ("color:", 2000, 8),
        ("color_premium:", 6000, 4),
        ("title:", 1000, 12),
        ("frame:", 3000, 6),
        ("bg:", 1500, 8),
    ],
)
def test_prices_match_the_design(prefix, price, count):
    # Editions and the custom title (sold on request) have their own prices.
    items = [i for i in catalog.ITEMS if i.key.startswith(prefix) and i.edition is None and not i.on_request]
    assert len(items) == count
    assert {i.price for i in items} == {price}


def test_single_items_match_the_design():
    assert catalog.BY_KEY["accent"].price == 800
    assert catalog.BY_KEY["badge_slot:4"].price == 1500
    assert catalog.BY_KEY["badge_slot:5"].price == 3000
    freeze = catalog.BY_KEY["streak_freeze"]
    assert (freeze.price, freeze.kind, freeze.max_stack) == (800, "consumable", 3)


def test_eight_base_colors_four_premium_none_is_gold():
    assert len(catalog.COLORS) == 8 and len(catalog.PREMIUM_COLORS) == 4
    for _, rgb in (*catalog.COLORS.values(), *catalog.PREMIUM_COLORS.values()):
        assert sum((a - b) ** 2 for a, b in zip(rgb, GOLD, strict=True)) ** 0.5 >= 40, rgb


def test_colors_are_readable_on_discord_dark_theme():
    for name, rgb in (*catalog.COLORS.values(), *catalog.PREMIUM_COLORS.values()):
        assert _contrast(rgb, DISCORD_DARK) >= 3, name


def test_premium_grants_the_base_colors():
    base = {f"color:{slug}" for slug in catalog.COLORS}
    for slug in catalog.PREMIUM_COLORS:
        assert base <= set(catalog.BY_KEY[f"color_premium:{slug}"].grants)


def test_a_base_color_grants_all_eight():
    base = {f"color:{slug}" for slug in catalog.COLORS}
    for key in base:
        assert set(catalog.BY_KEY[key].grants) == base


def test_badge_slot_5_requires_slot_4():
    assert catalog.requires(catalog.BY_KEY["badge_slot:5"]) == "badge_slot:4"
    assert catalog.requires(catalog.BY_KEY["badge_slot:4"]) is None


def test_every_visual_item_has_its_style():
    for item in (i for i in catalog.ITEMS if not i.on_request):  # a custom title has its text apart
        prefix, _, slug = item.key.partition(":")
        table = {"title": catalog.TITLES, "frame": catalog.FRAMES, "bg": catalog.BACKGROUNDS}.get(prefix)
        if table is not None:
            assert slug in table, item.key


def test_in_category_keeps_catalogue_order():
    assert [i.key for i in catalog.in_category("cadre")] == [f"frame:{s}" for s in catalog.FRAMES]


def test_backgrounds_keep_white_text_readable():
    # The card's text is near-white: the lower half of every background must stay dark enough.
    for name, _top, bottom in catalog.BACKGROUNDS.values():
        assert _contrast((247, 245, 240), bottom) >= 4.5, name

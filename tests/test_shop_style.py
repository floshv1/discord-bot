from bot.cogs.shop import catalog, style
from bot.cogs.shop.style import ProfileStyle


def test_default_style_resolves_to_the_plain_profile():
    r = style.resolve(style.DEFAULT)
    assert (r.top, r.bottom) == (style.DEFAULT_TOP, style.DEFAULT_BOTTOM)
    assert r.frame is None and r.title is None and r.name_color is None and r.splash_champion is None
    assert r.accent == style.DEFAULT_ACCENT


def test_known_keys_resolve_to_their_look():
    r = style.resolve(
        ProfileStyle(
            background="bg:ocean",
            frame="frame:neon",
            title="title:stratege",
            color="color_premium:glacier",
            accent="accent:menthe",
        )
    )
    _, top, bottom = catalog.BACKGROUNDS["ocean"]
    assert (r.top, r.bottom) == (top, bottom)
    assert r.frame == catalog.FRAMES["neon"]
    assert r.title == "Stratège"
    assert r.name_color == catalog.PREMIUM_COLORS["glacier"][1]
    assert r.accent == catalog.ACCENTS["menthe"][1]


def test_splash_background_names_the_champion():
    r = style.resolve(ProfileStyle(background="splash:Ahri"))
    assert r.splash_champion == "Ahri"
    assert (r.top, r.bottom) == (style.DEFAULT_TOP, style.DEFAULT_BOTTOM)


def test_unknown_keys_fall_back_to_defaults():
    r = style.resolve(
        ProfileStyle(background="bg:supprime", frame="frame:xx", title="title:?", color="color:nope", accent="zzz")
    )
    assert r == style.resolve(style.DEFAULT)

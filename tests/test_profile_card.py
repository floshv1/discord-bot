import dataclasses
import io

from PIL import Image

from bot.cogs.profile import card
from bot.cogs.profile.card import ProfileData


def _data(**over):
    base = dict(
        name="Flosh 🔥",
        color=(62, 207, 142),
        global_level=34,
        role_name="Niveau 30",
        season_number=1,
        season_level=12,
        season_rank=3,
        season_xp_in_level=150,
        season_xp_needed=627,
        lol_rank="Emeraude 2",
        lol_lane="Mid",
    )
    base.update(over)
    return ProfileData(**base)


def test_profile_card_size():
    assert Image.open(io.BytesIO(card.render_profile(_data(), None))).size == (1080, 1350)


def test_profile_without_lol_section_still_renders():
    data = card.render_profile(_data(lol_rank=None, lol_lane=None, season_rank=None, role_name=None), None)
    assert data[:8] == b"\x89PNG\r\n\x1a\n"


def test_profile_never_shows_raw_counters():
    names = {f.name for f in dataclasses.fields(ProfileData)}
    for forbidden in ("message", "voice", "vocal", "music", "minutes", "hours"):
        assert not any(forbidden in n for n in names), forbidden


def test_favourite_lane():
    def game(lane, pid=7):
        return {"teams": {"blue": [{"person_id": pid, "lane": lane}], "red": [{"person_id": 1, "lane": 0}]}}

    rows = [game(2), game(2), game(2), game(0)]
    assert card.favourite_lane(rows, 7) == "Mid"
    assert card.favourite_lane(rows, 99) is None
    assert card.favourite_lane([{"teams": '{"blue": [{"person_id": 7, "lane": 4}], "red": []}'}], 7) == "Sup"


import pytest  # noqa: E402

from bot.cogs.shop import catalog, style  # noqa: E402
from bot.cogs.shop.style import ProfileStyle  # noqa: E402


def _size(png: bytes) -> tuple[int, int]:
    return Image.open(io.BytesIO(png)).size


@pytest.mark.parametrize("key", [f"frame:{s}" for s in catalog.FRAMES])
def test_profile_renders_with_every_frame(key):
    r = style.resolve(ProfileStyle(frame=key))
    assert _size(card.render_profile(_data(), None, r)) == (1080, 1350)


@pytest.mark.parametrize("key", [f"bg:{s}" for s in catalog.BACKGROUNDS])
def test_profile_renders_with_every_background(key):
    r = style.resolve(ProfileStyle(background=key))
    assert _size(card.render_profile(_data(), None, r)) == (1080, 1350)


def test_profile_renders_with_a_splash_background_even_broken():
    r = style.resolve(ProfileStyle(background="splash:Ahri"))
    buf = io.BytesIO()
    Image.new("RGB", (1215, 717), (200, 40, 40)).save(buf, "JPEG")
    assert _size(card.render_profile(_data(), None, r, splash=buf.getvalue())) == (1080, 1350)
    assert _size(card.render_profile(_data(), None, r, splash=b"pas une image")) == (1080, 1350)


def test_title_is_drawn_under_the_name():
    plain = Image.open(io.BytesIO(card.render_profile(_data(), None)))
    titled_style = style.resolve(ProfileStyle(title="title:stratege"))
    titled = Image.open(io.BytesIO(card.render_profile(_data(), None, titled_style)))
    band = (300, 480, 780, 540)
    assert plain.crop(band).tobytes() != titled.crop(band).tobytes()


def test_badges_are_drawn_at_the_bottom():
    plain = Image.open(io.BytesIO(card.render_profile(_data(), None)))
    badged = Image.open(io.BytesIO(card.render_profile(_data(), None, badges=["Bavard", "Mécène", "Podium"])))
    band = (80, 1190, 1000, 1250)
    assert plain.crop(band).tobytes() != badged.crop(band).tobytes()


def test_cabin_name_colour_overrides_the_role_colour():
    r = style.resolve(ProfileStyle(color="color:corail"))
    assert card.name_color_for(_data(), r) == catalog.COLORS["corail"][1]
    assert card.name_color_for(_data(), style.resolve(style.DEFAULT)) == _data().color

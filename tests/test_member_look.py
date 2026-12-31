"""One member drawn the same way on every image: framed avatar in a fixed box, coloured name, title pill."""

import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image

from bot.cogs.shop import catalog, faces
from bot.cogs.shop import service as shop_service
from bot.cogs.shop.style import Resolved
from bot.render import core, member
from bot.render.editions import EFFECT_KEYS
from bot.render.member import Look

GOLD = catalog.FRAMES["dore"]
FLAMES = catalog.FRAMES["lol2027"]


def _looks():
    return [
        Look("Flo"),
        Look("Flo", frame_colors=GOLD.colors),
        Look("Flo", frame_colors=catalog.FRAMES["neon"].colors, frame_glow=True),
        Look("Flo", frame_colors=FLAMES.colors, frame_glow=True, frame_effect="flammes"),
    ]


@pytest.mark.parametrize("box", [28, 96])
def test_framed_avatar_is_exactly_the_box(box):
    for look in _looks():
        img = member.framed_avatar(look, box)
        assert img.size == (box, box)
        assert img.mode == "RGBA"


def _solid_avatar(colour=(0, 0, 255)):
    out = io.BytesIO()
    Image.new("RGB", (64, 64), colour).save(out, "PNG")
    return out.getvalue()


@pytest.mark.parametrize("effect", EFFECT_KEYS)
def test_an_edition_effect_fills_the_box_and_keeps_the_face_visible(effect):
    look = Look("Flo", _solid_avatar(), FLAMES.colors, True, effect)
    img = member.framed_avatar(look, 116)
    left, top, right, bottom = img.getchannel("A").point(lambda a: 255 if a > 40 else 0).getbbox()
    assert min(left, top, 116 - right, 116 - bottom) <= 4
    face = [x for x in range(116) if img.getpixel((x, 58))[2] > 200 and img.getpixel((x, 58))[0] < 40]
    assert len(face) >= 0.6 * 116


def test_framed_avatar_survives_a_broken_avatar():
    look = Look("Flo", avatar=b"\x89PNG broken", frame_colors=GOLD.colors)
    assert member.framed_avatar(look, 64).size == (64, 64)


def test_name_fill_defaults_to_text():
    assert member.name_fill(Look("Flo")) == core.TEXT
    assert member.name_fill(Look("Flo", name_color=(1, 2, 3))) == (1, 2, 3)


def test_pill_aligns_right_and_returns_width():
    img = Image.new("RGBA", (400, 60), (0, 0, 0, 255))
    width = member.pill(img, 300, 10, "Le Roi", (255, 0, 0), align="right")
    assert width > 0
    assert img.getpixel((310, 25)) == (0, 0, 0, 255)  # nothing right of the anchor
    assert img.getpixel((300 - width // 2, 12)) != (0, 0, 0, 255)


def test_pill_skips_emoji_only_text():
    img = Image.new("RGBA", (200, 60), (0, 0, 0, 255))
    assert member.pill(img, 10, 10, "🔥🔥", (255, 0, 0)) == 0


def test_to_look_copies_frame_title_and_colour():
    resolved = Resolved(frame=FLAMES, title="Saison 2027", name_color=(10, 20, 30))
    look = faces.to_look("Flo", b"x", resolved)
    assert look == Look(
        "Flo",
        avatar=b"x",
        frame_colors=FLAMES.colors,
        frame_glow=FLAMES.glow,
        frame_effect="flammes",
        title="Saison 2027",
        name_color=(10, 20, 30),
    )


def test_to_look_without_style_is_plain():
    assert faces.to_look("Flo", None, None) == Look("Flo")


def _avatar_bytes():
    out = io.BytesIO()
    Image.new("RGB", (8, 8), (200, 10, 10)).save(out, "PNG")
    return out.getvalue()


def _guild(*ids):
    members = {}
    for i in ids:
        asset = MagicMock()
        asset.key = f"a{i}"
        sized = MagicMock()
        sized.read = AsyncMock(return_value=_avatar_bytes())
        asset.replace = MagicMock(return_value=sized)
        members[i] = SimpleNamespace(id=i, name=f"user{i}", display_name=f"M{i}", display_avatar=asset)
    return SimpleNamespace(id=10, get_member=members.get), members


@pytest.fixture(autouse=True)
def _empty_cache():
    faces._avatars.clear()


async def test_member_looks_never_raises():
    guild, _ = _guild(1)
    with patch.object(shop_service, "looks", AsyncMock(side_effect=RuntimeError("db"))):
        looks = await faces.member_looks(guild, [1])
    assert looks[1].name == "M1" and looks[1].frame_colors == () and looks[1].avatar


async def test_member_looks_caches_avatars():
    guild, members = _guild(1)
    with patch.object(shop_service, "looks", AsyncMock(return_value={})):
        await faces.member_looks(guild, [1])
        await faces.member_looks(guild, [1])
    assert members[1].display_avatar.replace.return_value.read.await_count == 1


async def test_member_looks_skips_absent_members():
    guild, _ = _guild(1)
    with patch.object(shop_service, "looks", AsyncMock(return_value={1: Resolved(frame=GOLD)})):
        looks = await faces.member_looks(guild, [1, 2])
    assert set(looks) == {1}
    assert looks[1].frame_colors == GOLD.colors


@pytest.mark.parametrize(
    "shown, drawn",
    [
        ("Flosh", "Flosh"),
        ("Éloïse d'Arc", "Éloïse d'Arc"),
        ("𝕱𝖑𝖔𝖘𝖍", "Flosh"),
        ("Flosh 🦊", "Flosh"),
        ("🦊✨", "user1"),
        ("\u13a0\U00012000", None),
        ("★ ~", "user1"),
    ],
)
async def test_names_are_always_readable(shown, drawn):
    guild, members = _guild(1)
    members[1].display_name = shown
    with patch.object(shop_service, "looks", AsyncMock(return_value={})):
        name = (await faces.member_looks(guild, [1]))[1].name
    assert name == drawn if drawn else name


def test_characters_the_font_lacks_are_dropped():
    # U+0378 is unassigned: no font draws it, whatever the machine.
    assert not core.can_draw("\u0378")
    assert core.can_draw("é") and core.can_draw("A")
    with patch.object(core, "can_draw", side_effect=lambda ch: ch.isascii()):
        assert faces.drawable_name("さくら Flo", "user1") == "Flo"
        assert faces.drawable_name("さくら", "user1") == "user1"


def test_a_corrupt_png_gives_the_initial():
    with patch.object(core.Image, "open", side_effect=SyntaxError("broken PNG file")):
        assert core.avatar_disc(b"x", 32, "Flo").size == (32, 32)

"""Limited-edition artwork: scenes (backgrounds) and frame effects, drawn by the bot."""

import time

import pytest

from bot import render
from bot.render import editions


@pytest.mark.parametrize("key", editions.SCENE_KEYS)
def test_every_scene_has_the_requested_size_and_is_deterministic(key):
    first = editions.scene(key, (540, 675))
    assert first is not None and first.size == (540, 675)
    assert first.tobytes() == editions.scene(key, (540, 675)).tobytes()


def test_scene_cache_returns_a_copy():
    img = editions.scene("noel", (200, 250))
    before = editions.scene("noel", (200, 250)).tobytes()
    img.paste((255, 0, 0), (0, 0, 200, 250))
    assert editions.scene("noel", (200, 250)).tobytes() == before


def test_unknown_scene_or_effect_is_none():
    assert editions.scene("nope", (100, 100)) is None
    assert editions.effect_frame(render.avatar_disc(None, 100, "Flo"), "nope") is None


@pytest.mark.parametrize("key", editions.SCENE_KEYS)
def test_first_scene_draw_is_under_a_second(key):
    editions.clear_cache()
    start = time.perf_counter()
    editions.scene(key, (1080, 1350))
    assert time.perf_counter() - start < 1.0


@pytest.mark.parametrize("key", editions.EFFECT_KEYS)
@pytest.mark.parametrize("size", [96, 160, 240, 280])
def test_effect_frame_centres_the_disc_and_stays_inside(key, size):
    disc = render.avatar_disc(None, size, "Flo")
    out = editions.effect_frame(disc, key)
    assert out is not None and out.width == out.height and out.width > size
    c = out.width // 2
    assert out.getpixel((c, c)) == disc.getpixel((size // 2, size // 2))
    alpha = out.getchannel("A")
    edge = [alpha.getpixel((x, 0)) for x in range(out.width)] + [alpha.getpixel((0, y)) for y in range(out.height)]
    assert max(edge) == 0  # nothing cut off at the border


def test_styled_frame_uses_the_effect_and_falls_back_to_the_ring():
    disc = render.avatar_disc(None, 160, "Flo")
    plain = render.styled_frame(disc, [(255, 0, 0)], False)
    unknown = render.styled_frame(disc, [(255, 0, 0)], False, effect="nope")
    assert render.to_png(plain) == render.to_png(unknown)
    flames = render.styled_frame(disc, [(255, 0, 0)], False, effect="flammes")
    assert flames.size != plain.size
    assert flames.mode == "RGBA"

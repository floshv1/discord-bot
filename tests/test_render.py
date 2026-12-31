"""Shared drawing kit: the pieces every bot image (profile, podiums, level cards, Wrapped) is built from."""

import io

from PIL import Image

from bot import render

GOLD = (232, 185, 49)


def test_translucent_fill_blends_instead_of_overwriting():
    img = Image.new("RGBA", (100, 100), (0, 0, 0, 255))
    render.rounded(img, (10, 10, 90, 90), (255, 255, 255, 40))
    r, _, _, a = img.getpixel((50, 50))
    assert 30 <= r <= 50
    assert a == 255  # still opaque: the layer was composited, not pasted over the alpha


def test_avatar_falls_back_to_an_initial():
    disc = render.avatar_disc(b"pas une image", 100, "Flosh")
    assert disc.size == (100, 100)


def test_avatar_frame_draws_a_ring():
    disc = render.avatar_disc(None, 100, "Flosh", frame=GOLD)
    w, _ = disc.size
    assert disc.getpixel((w // 2, 2))[:3] == GOLD


def test_progress_bar_clamps():
    img = Image.new("RGBA", (300, 40), (0, 0, 0, 255))
    render.progress_bar(img, 10, 10, 200, 20, 1.7, (255, 0, 0))
    assert img.getpixel((230, 20))[:3] == (0, 0, 0)
    assert img.getpixel((150, 20))[:3] == (255, 0, 0)


def test_chip_returns_the_next_x():
    img = Image.new("RGBA", (600, 100), (0, 0, 0, 255))
    assert render.chip(img, 10, 10, "Badge", (255, 255, 255), (40, 40, 40)) > 10


def test_splash_background_without_splash_is_plain():
    bg = render.splash_background(None, (14, 15, 22), size=(108, 135))
    assert bg.size == (108, 135)
    assert bg.getpixel((50, 130))[:3] == (14, 15, 22)


def test_to_png_round_trips():
    data = render.to_png(render.gradient((0, 0, 0), (255, 255, 255), size=(20, 30)))
    assert Image.open(io.BytesIO(data)).size == (20, 30)


def test_wrapped_and_loldle_use_the_shared_module():
    from bot.cogs.wrapped import cards

    assert cards.font is render.font
    assert cards.clean_text is render.clean_text


def test_styled_frame_draws_a_coloured_ring_around_the_avatar():
    disc = render.avatar_disc(None, 100, "Flosh")
    framed = render.styled_frame(disc, ((255, 0, 0), (255, 0, 0)), glow=False)
    assert framed.width > disc.width
    top_ring = framed.getpixel((framed.width // 2, (framed.width - disc.width) // 4))
    assert top_ring[:3] == (255, 0, 0)


def test_styled_frame_with_glow_is_larger():
    disc = render.avatar_disc(None, 100, "Flosh")
    plain = render.styled_frame(disc, ((0, 255, 255),), glow=False)
    glowing = render.styled_frame(disc, ((0, 255, 255),), glow=True)
    assert glowing.width > plain.width


def test_badge_row_stays_inside_the_card():
    img = render.gradient((0, 0, 0), (0, 0, 0), (1080, 1350))
    labels = ["Encyclopédie des champions", "Série de 100 jours", "Pilier du chat", "Habitué des customs", "Mécène"]
    boxes = render.badge_row(img, 540, 1200, labels, (150, 110, 255), max_width=1080 - 160)
    assert len(boxes) == 5
    assert min(b[0] for b in boxes) >= 80 and max(b[2] for b in boxes) <= 1080 - 80

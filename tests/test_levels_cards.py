import io

from PIL import Image

from bot.cogs.levels import cards


def test_level_card_size():
    data = cards.render_level_card("Flosh 🔥", (62, 207, 142), 40, "Niveau 40", 800, None)
    assert Image.open(io.BytesIO(data)).size == (1080, 540)


def test_level_card_without_role():
    data = cards.render_level_card("Kiwi", (247, 245, 240), 7, None, 140, None)
    assert data[:8] == b"\x89PNG\r\n\x1a\n"

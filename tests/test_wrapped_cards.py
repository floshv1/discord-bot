import io

import pytest
from PIL import Image

from bot.cogs.wrapped import cards, rules

FULL = rules.finalize(
    {
        1: {
            "messages": 12_345_678,
            "night_share": 0.31,
            "top_channel_id": 10,
            "peak_hour": 23,
            "voice_seconds": 999_999_999,
            "longest_session_seconds": 43_200,
            "buddy_id": 2,
            "buddy_seconds": 7200,
            "tracks": 250,
            "top_tracks": [["Un titre beaucoup trop long pour tenir sur une seule ligne de la carte", "Artiste", 40]]
            * 3,
            "top_artist": "Artiste",
            "max_balance": 99_999_999,
            "claims": 300,
            "bets": 80,
            "best_win": 5000,
            "worst_loss": -4000,
            "net_bets": 1000,
            "loldle_wins": 12,
            "loldle_best_streak": 9,
            "loldle_avg_tries": 3.25,
            "customs_played": 4,
            "customs_organised": 2,
            "monthly_messages": [0, 0, 0, 0, 12_000, 900, 4, 0, 1500, 2_000_000, 80, 3],
            "monthly_voice": [0, 0, 0, 0, 3600, 900_000_000, 0, 1200, 72_000, 7200, 36_000, 600],
        },
        2: {"messages": 1},
    }
)[1]

CTX = cards.CardContext(
    name="🔥🔥 " + "x" * 60,
    avatar=None,
    guild_name="Le Serveur 🎉",
    names={2: "Binôme"},
    channels={10: "général"},
)


def _size(png: bytes) -> tuple[int, int]:
    with Image.open(io.BytesIO(png)) as image:
        return image.size


@pytest.mark.parametrize("key", cards.ALL_CARDS)
def test_every_card_renders_at_full_size_with_extreme_values(key):
    assert _size(cards.render_card(key, FULL, CTX, 1, len(cards.ALL_CARDS))) == (cards.WIDTH, cards.HEIGHT)


@pytest.mark.parametrize("key", cards.ALL_CARDS)
def test_every_card_renders_with_almost_nothing(key):
    stats = rules.finalize({1: {"messages": 1}})[1]
    ctx = cards.CardContext(name="", avatar=b"not an image", guild_name="", names={}, channels={})
    assert _size(cards.render_card(key, stats, ctx, 1, 1)) == (cards.WIDTH, cards.HEIGHT)


def test_plan_skips_cards_without_data():
    stats = {"messages": 50, "voice_seconds": 0, "tracks": 3}
    keys = cards.plan_cards(stats)
    assert keys[0] == "intro" and keys[-2:] == ["title", "recap"]
    assert "messages" in keys
    assert "voice" not in keys
    assert "coins" not in keys
    assert "games" not in keys


def test_plan_keeps_everything_for_a_full_profile():
    assert cards.plan_cards(FULL) == list(cards.ALL_CARDS)


def test_clean_text_drops_glyphs_the_font_cannot_draw():
    assert cards.clean_text("🔥 Flosh 🎉").strip() == "Flosh"
    assert cards.clean_text("Équipe") == "Équipe"


def test_server_recap_renders():
    summary = {
        "members": 12,
        "totals": {"messages": 50000, "voice_seconds": 3_600_000, "tracks": 200, "bets": 30, "loldle_wins": 40},
        "podiums": {"voice_seconds": [[1, 7200], [2, 3600]], "messages": [[2, 900]], "loldle_wins": []},
        "top_track": ["Titre", "Artiste", 12],
        "busiest_day": "2026-06-01",
        "busiest_day_messages": 900,
        "top_channel_id": 10,
    }
    assert _size(cards.render_server(summary, CTX)) == (cards.WIDTH, cards.HEIGHT)


def test_coins_card_shows_no_rank_it_could_be_misread_as():
    # The big number is the coin record: a bets rank under it would read as a wealth rank.
    assert cards.BUILDERS["coins"](FULL, CTX).badge is None


def test_months_card_starts_at_the_first_active_month_and_highlights_the_best():
    stats = {"monthly_messages": [0, 0, 0, 0, 10, 200, 0, 0, 0, 0, 0, 5], "monthly_voice": [0] * 5 + [7200] + [0] * 6}
    layout = cards.BUILDERS["months"](stats, CTX)
    assert [c.title for c in layout.charts] == ["Heures de vocal", "Messages"]
    voice, messages = layout.charts
    assert messages.labels == "MJJASOND"  # May to December
    assert messages.best == 1 and "juin" in layout.unit
    assert voice.shown[1] == "2" and voice.shown[0] == ""


def test_months_card_skips_a_series_without_data():
    stats = {"monthly_messages": [0] * 11 + [3]}
    assert cards.plan_cards(stats).count("months") == 1
    layout = cards.BUILDERS["months"](stats, CTX)
    assert [c.title for c in layout.charts] == ["Messages"]
    assert _size(cards.render_card("months", stats, CTX, 1, 1)) == (cards.WIDTH, cards.HEIGHT)


def test_plan_has_no_months_card_without_monthly_data():
    assert "months" not in cards.plan_cards({"messages": 50})


def test_server_months_and_top_ten_render():
    summary = {
        "monthly_messages": [0, 0, 0, 0, 3000, 8000, 4000, 900, 6000, 12000, 9000, 1500],
        "monthly_voice": [0] * 4 + [400 * 3600] * 8,
        "top_people": {
            "voice_seconds": [[uid, (11 - uid) * 90_000] for uid in range(1, 11)],
            "messages": [[uid, (11 - uid) * 1500] for uid in range(1, 11)],
        },
    }
    ctx = cards.CardContext(
        name="Bot", avatar=None, guild_name="Le Serveur", names={1: "Un pseudo vraiment très long 🔥"}
    )
    assert _size(cards.render_server_months(summary, ctx)) == (cards.WIDTH, cards.HEIGHT)
    assert _size(cards.render_server_people(summary, ctx)) == (cards.WIDTH, cards.HEIGHT)


def test_server_extra_images_are_skipped_for_an_older_snapshot():
    assert cards.render_server_months({}, CTX) is None
    assert cards.render_server_people({}, CTX) is None

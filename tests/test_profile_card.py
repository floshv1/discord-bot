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

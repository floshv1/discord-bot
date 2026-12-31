"""Formats, replacements and series: the rules by value."""

import json
import random

import pytest

from bot.cogs.customs import rules
from bot.cogs.customs.lolamis import Slot, Teams

TEAMS = Teams(tuple(Slot(i, i) for i in range(5)), tuple(Slot(5 + i, i) for i in range(5)), 0.6)


def game(number, winner, series, teams=TEAMS):
    return {"number": number, "winner": winner, "series": series, "teams": json.dumps(teams.to_json())}


def test_random_teams_use_everyone_once_and_every_lane():
    t = rules.random_teams(list(range(10)), random.Random(1))
    assert sorted(t.person_ids()) == list(range(10))
    assert [s.lane for s in t.blue] == [s.lane for s in t.red] == [0, 1, 2, 3, 4]
    assert t != rules.random_teams(list(range(10)), random.Random(2))


def test_rematch_swaps_the_sides_only():
    t = rules.rematch(TEAMS)
    assert (t.blue, t.red, t.p_blue) == (TEAMS.red, TEAMS.blue, pytest.approx(0.4))


def test_replacement_takes_the_same_side_and_lane():
    t = rules.replace(TEAMS, 3, 42)
    assert Slot(42, 3) in t.blue and 3 not in t.person_ids() and t.red == TEAMS.red


@pytest.mark.parametrize("out, into", [(99, 42), (3, 4), (3, 3)])
def test_impossible_replacements_are_refused(out, into):
    with pytest.raises(ValueError):
        rules.replace(TEAMS, out, into)


def test_swapping_lanes_inside_a_team_keeps_the_sides():
    assert rules.same_sides(TEAMS, rules.swap(TEAMS, 0, 1))
    assert not rules.same_sides(TEAMS, rules.swap(TEAMS, 0, 5))


def test_the_series_score_follows_the_teams_not_the_colour():
    flipped = rules.rematch(TEAMS)
    # The first blue team wins game 1 as blue, then game 2 as red: 2-0 for them.
    games = [game(1, "blue", 1), game(2, "red", 1, flipped)]
    assert rules.series_score(games) == (0, 2)  # game 2 is on the card: they are red there
    assert rules.series_score([*games, game(3, None, 1)]) == (2, 0)


def test_no_series_score_outside_a_rematch():
    assert rules.series_score([game(1, "blue", 1), game(2, "blue", 2)]) is None
    assert rules.series_score([]) is None


def test_most_wins_names_the_best_of_the_evening():
    games = [game(1, "blue", 1), game(2, "blue", 2), game(3, "red", 3), game(4, None, 4)]
    assert rules.most_wins(games) == [(pid, 2) for pid in range(5)]
    assert rules.most_wins([game(1, None, 1)]) == []


# --- captains ------------------------------------------------------------------------------------


def _play(draft):
    order = []
    while (side := rules.draft_turn(draft)) is not None:
        order.append(side)
        draft = rules.draft_pick(draft, draft["pool"][0], rules.draft_lanes(draft)[0])
    return draft, order


def test_draft_order_is_1_2_2_2_1():
    draft, order = _play(rules.new_draft(0, 1, list(range(10)), None))
    assert order == ["blue", "red", "red", "blue", "blue", "red", "red", "blue"]
    t = rules.draft_teams(draft)
    assert sorted(t.person_ids()) == list(range(10))
    assert [s.lane for s in t.blue] == [s.lane for s in t.red] == [0, 1, 2, 3, 4]
    assert Slot(0, 4) in t.blue and Slot(1, 4) in t.red  # the captains take the lane left


def test_draft_refuses_a_taken_player_or_lane():
    draft = rules.new_draft(0, 1, list(range(10)), None)
    draft = rules.draft_pick(draft, 5, 2)
    draft = rules.draft_pick(draft, 6, 2)
    for pid, lane in ((5, 0), (0, 0), (7, 2), (7, 9)):
        with pytest.raises(ValueError):
            rules.draft_pick(draft, pid, lane)


def test_draft_needs_two_different_captains_among_the_ten():
    for blue, red in ((0, 0), (0, 99)):
        with pytest.raises(ValueError):
            rules.new_draft(blue, red, list(range(10)), None)


def test_a_draft_survives_json():
    draft = rules.draft_pick(rules.new_draft(0, 1, list(range(10)), 3), 5, 2)
    assert json.loads(json.dumps(draft)) == draft

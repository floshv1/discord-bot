import datetime as dt

from bot.cogs.wrapped import rules

PARIS = rules.PARIS


def _at(y, m, d, h, mi=0, s=0):
    return dt.datetime(y, m, d, h, mi, s, tzinfo=PARIS)


def test_availability_opens_at_release_and_closes_after_january():
    assert rules.availability(_at(2026, 12, 4, 19, 59)) == "before"
    assert rules.availability(_at(2026, 12, 4, 20, 0)) == "open"
    assert rules.availability(_at(2027, 1, 31, 23, 59)) == "open"
    assert rules.availability(_at(2027, 2, 1, 0, 0)) == "closed"


def test_flattering_rank_only_shows_the_top_half():
    assert rules.flattering_rank(1, 10) == "1er du serveur"
    assert rules.flattering_rank(2, 10) == "Top 20 % du serveur"
    assert rules.flattering_rank(5, 10) == "Top 50 % du serveur"
    assert rules.flattering_rank(6, 10) is None
    assert rules.flattering_rank(None, 10) is None


def test_ranks_share_ties_and_skip_zero():
    assert rules.ranks({1: 10, 2: 30, 3: 30, 4: 0}) == {2: 1, 3: 1, 1: 3}


def test_best_streak_counts_consecutive_days():
    days = [dt.date(2026, 11, d) for d in (22, 23, 24, 26, 27)]
    assert rules.best_streak(days) == 3
    assert rules.best_streak([]) == 0
    assert rules.best_streak(list(reversed(days))) == 3


def test_archetype_takes_the_best_percentile_above_its_minimum():
    stats = {"voice_seconds": 20 * 3600, "messages": 500}
    # 2nd of 10 in voice, 1st in messages → messages wins.
    assert rules.pick_archetype(stats, {"voice_seconds": 2, "messages": 1}, 10).key == "talker"


def test_archetype_tie_follows_list_order():
    stats = {"voice_seconds": 20 * 3600, "messages": 500}
    assert rules.pick_archetype(stats, {"voice_seconds": 1, "messages": 1}, 10).key == "voice"


def test_archetype_minimum_is_required():
    stats = {"voice_seconds": 3600, "messages": 10}
    assert rules.pick_archetype(stats, {"voice_seconds": 1, "messages": 1}, 10).key == "quiet"


def test_night_owl_needs_a_real_share_of_night_messages():
    owl = {"messages": 80, "night_share": 0.4}
    assert rules.pick_archetype(owl, {"night_share": 1}, 10).key == "night"
    few = {"messages": 30, "night_share": 0.9}
    assert rules.pick_archetype(few, {"night_share": 1}, 10).key == "quiet"


def test_finalize_adds_ranks_population_and_archetype():
    raw = {
        1: {"messages": 300, "voice_seconds": 0},
        2: {"messages": 10, "voice_seconds": 50 * 3600},
        3: {"messages": 5},
    }
    out = rules.finalize(raw)
    assert out[1]["n"] == 3
    assert out[1]["ranks"]["messages"] == 1
    assert out[1]["archetype"] == "talker"
    assert out[2]["archetype"] == "voice"
    assert out[3]["archetype"] == "quiet"


def test_has_data():
    assert not rules.has_data({})
    assert not rules.has_data({"messages": 0, "voice_seconds": 0})
    assert not rules.has_data({"tracks": 3})  # music history is too partial this year
    assert rules.has_data({"bets": 1})


def test_night_rank_ignores_members_below_the_message_minimum():
    raw = {1: {"messages": 2, "night_share": 0.5}, 2: {"messages": 100, "night_share": 0.3}}
    out = rules.finalize(raw)
    assert out[2]["ranks"]["night_share"] == 1
    assert "night_share" not in out[1]["ranks"]

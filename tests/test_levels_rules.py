from types import SimpleNamespace

from bot.cogs.levels import rules


def test_cost_grows_ten_percent_per_level():
    assert [rules.cost(n) for n in (1, 2, 3, 10)] == [200, 220, 242, 471]


def test_level_of_thresholds():
    assert [rules.level_of(x) for x in (0, 199, 200, 419, 420)] == [0, 0, 1, 1, 2]


def test_progress_inside_a_level():
    assert rules.progress(300) == (1, 100, 220)


def test_message_counts():
    assert rules.message_counts("ok", False) is False
    assert rules.message_counts("  salut  ", False) is True
    assert rules.message_counts("", True) is True


def test_voice_xp_slows_after_two_hours_and_stops_after_six():
    assert [rules.voice_xp(m) for m in (0, 119, 120, 121, 122, 359, 360, 500)] == [1, 1, 1, 0, 1, 0, 0, 0]


def test_eligible_listeners_skip_bots_and_deafened():
    def m(bot=False, deaf=False, self_deaf=False):
        return SimpleNamespace(bot=bot, deaf=deaf, self_deaf=self_deaf)

    assert rules.eligible_listeners([m(bot=True), m(self_deaf=True), m(), m()]) == 2


def test_role_tier():
    assert rules.role_tier(9) is None
    assert rules.role_tier(10) == 10
    assert rules.role_tier(47) == 40
    assert rules.role_tier(130) == 100


def test_season_rewards_pay_every_level_crossed():
    assert rules.season_rewards(4, 7) == [(5, 100), (6, 120), (7, 140)]
    assert rules.season_rewards(7, 7) == []


def test_a_year_of_median_activity_reaches_about_level_34():
    assert 33 <= rules.level_of(140 * 365) <= 35

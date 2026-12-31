"""An evening any signed-up player can run: rights, votes with names, replacement, formats, captains."""

import datetime as dt
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.customs import cog as customs_cog
from bot.cogs.customs import embeds, rules, service
from bot.cogs.customs.lolamis import LolAmisError, Person, Slot, Teams
from bot.cogs.customs.views import CaptainsPicker, FormatPicker, PersonPicker

ORGANISER, OUTSIDER = 1, 2
TEAMS = Teams(tuple(Slot(i, i) for i in range(5)), tuple(Slot(5 + i, i) for i in range(5)), 0.52)
SLOT = dt.datetime(2027, 1, 1, 20, tzinfo=dt.UTC)


class Db:
    """service.py's evening state in memory, with the same « too late » answers."""

    def __init__(self, status="signup", players=10, **custom):
        self.custom = {
            "id": 5, "guild_id": 10, "organiser_id": ORGANISER, "channel_id": 20, "message_id": 30,
            "mode": "fixed", "start_at": SLOT, "status": status, "draft": None, "last_action": None,
        } | custom  # fmt: skip
        self.rows = [{"id": i, "user_id": 100 + i, "person_id": i} for i in range(players)]
        self.played: list[dict] = []
        self.votes_by_slot: dict = {}

    def play(self, winner=None, teams=TEAMS, series=None, fmt="balanced", gid=None):
        n = len(self.played) + 1
        self.played.append(
            {"number": n, "teams": json.dumps(teams.to_json()), "winner": winner, "lolamis_game_id": gid,
             "format": fmt, "series": series or n}
        )  # fmt: skip
        self.custom["status"] = "teams"
        return self

    async def get(self, cid):
        return dict(self.custom)

    async def games(self, cid):
        return [dict(g) for g in self.played]

    async def signups(self, cid):
        return list(self.rows)

    async def votes(self, cid):
        return self.votes_by_slot

    async def set_action(self, cid, text):
        self.custom["last_action"] = text

    def _draft_is(self, draft):
        now = self.custom["draft"]
        return (json.loads(now) if now else None) == draft

    async def add_game(self, cid, teams, fmt="balanced", series=None, draft=None):
        if not self._draft_is(draft) or any(g["winner"] is None for g in self.played):
            return None
        self.play(None, Teams.from_json(teams), series, fmt)
        self.custom["draft"] = None
        return len(self.played)

    async def set_game_teams(self, cid, number, teams, *, expected=None, fmt=None, series=None, draft=None):
        g = self.played[number - 1]
        if not self._draft_is(draft) or g["winner"] or (expected is not None and json.loads(g["teams"]) != expected):
            return False
        g |= {"teams": json.dumps(teams), "format": fmt or g["format"], "series": series or g["series"]}
        self.custom["draft"] = None
        return True

    async def claim_winner(self, cid, number, winner):
        g = self.played[number - 1]
        if g["winner"]:
            return False
        g["winner"] = winner
        return g["teams"]

    async def flip_winner(self, cid, number, winner):
        g = self.played[number - 1]
        if number != len(self.played) or g["winner"] in (None, winner):
            return False
        g["winner"] = winner
        return True

    async def set_lolamis_game_id(self, cid, number, gid):
        self.played[number - 1]["lolamis_game_id"] = gid

    async def start_draft(self, cid, draft):
        if self.custom["draft"]:
            return False
        self.custom["draft"] = json.dumps(draft)
        return True

    async def save_draft(self, cid, old, new):
        if not self.custom["draft"] or json.loads(self.custom["draft"]) != old:
            return False
        self.custom["draft"] = json.dumps(new) if new else None
        return True

    async def replace_signup(self, cid, out, into, user_id, *, number=None, expected=None, teams=None):
        if number is not None and not await self.set_game_teams(cid, number, teams, expected=expected):
            return False
        self.rows = [r for r in self.rows if r["person_id"] != into]
        row = next((r for r in self.rows if r["person_id"] == out), None)
        if row is None:
            return False
        row |= {"person_id": into, "user_id": user_id}
        return True

    async def remove_signup(self, cid, uid):
        n = len(self.rows)
        self.rows = [r for r in self.rows if r["user_id"] != uid]
        return len(self.rows) < n


@pytest.fixture
def make():
    patches = []

    def build(**kw):
        db = Db(**kw)
        names = [n for n in vars(Db) if not n.startswith("_") and hasattr(service, n)]
        p = patch.multiple(service, **{n: getattr(db, n) for n in names}, remove_votes=AsyncMock())
        p.start()
        patches.append(p)
        c = customs_cog.CustomsCog(MagicMock())
        c.client = MagicMock()
        c.client.generate = AsyncMock(return_value=TEAMS)
        c.client.evaluate = AsyncMock(side_effect=lambda t: Teams(t.blue, t.red, 0.47))
        c.client.find_game = AsyncMock(return_value=None)
        c.client.record_game = AsyncMock(side_effect=[70 + i for i in range(9)])
        c.client.set_winner = AsyncMock()
        c.client.list_persons = AsyncMock(
            return_value=[Person(i, f"P{i}", "Or I", str(100 + i)) for i in range(12)] + [Person(50, "Guest", "", None)]
        )
        return c, db

    yield build
    for p in patches:
        p.stop()


def click(uid=103, mod=False):
    i = MagicMock()
    i.user.id = uid
    i.user.guild_permissions.manage_messages = mod
    done = [False]
    i.response.is_done = lambda: done[0]

    async def answer(*a, **k):
        done[0] = True

    i.response.defer = AsyncMock(side_effect=answer)
    i.response.send_message = AsyncMock(side_effect=answer)
    i.followup.send = AsyncMock()
    return i


def said(i):
    calls = [*i.response.send_message.await_args_list, *i.followup.send.await_args_list]
    return calls[-1].args[0], calls[-1].kwargs.get("view")


async def press(cog, action, uid=103, arg=None, mod=False):
    i = click(uid, mod)
    await cog.handle(i, action, 5, arg)
    return said(i)


async def choose(cog, action, fmt, uid=103):
    """Press the button, then a format. Returns the bot's last answer."""
    _, view = await press(cog, action, uid)
    assert isinstance(view, FormatPicker)
    i = click(uid)
    await view.on_pick(i, fmt)
    return said(i)


# --- who may do what -----------------------------------------------------------------------------


async def test_any_signed_up_player_runs_the_evening_without_the_organiser(make):
    cog, db = make()
    await choose(cog, "gen", "balanced")
    await press(cog, "win", arg=0)
    await choose(cog, "next", "balanced", uid=107)
    assert [g["winner"] for g in db.played] == ["blue", None]
    assert "<@107>" in db.custom["last_action"]


@pytest.mark.parametrize("action", ["gen", "regen", "swap", "replace", "win", "fix", "next", "guest", "undraft"])
async def test_someone_not_signed_up_cannot_touch_the_evening(make, action):
    cog, db = make()
    if action != "gen":
        db.play("blue" if action in ("next", "fix") else None)
    before = json.dumps(db.played)
    text, view = await press(cog, action, uid=OUTSIDER, arg=0)
    assert "inscrits" in text and view is None and json.dumps(db.played) == before


async def test_ending_and_cancelling_stay_with_the_organiser_and_mods(make):
    cog, _ = make()
    for action in ("end", "cancel"):
        with patch.object(service, "end", AsyncMock()) as end:
            text, _ = await press(cog, action)
        end.assert_not_awaited()
        assert "organisateur" in text


async def test_a_wrong_winner_is_fixed_once_and_reaches_lolamis(make):
    cog, db = make()
    db.play("blue", gid=77)
    await press(cog, "fix", arg=1)
    text, _ = await press(cog, "fix", uid=104, arg=1)  # the same click by someone else
    assert db.played[0]["winner"] == "red" and "déjà" in text
    cog.client.set_winner.assert_awaited_once_with(77, TEAMS, "red")


# --- votes ---------------------------------------------------------------------------------------


def test_the_vote_card_names_everyone():
    names = [f"<@{i}>" for i in range(18)]
    e = embeds.build_signup_embed(
        {"mode": "vote", "organiser_id": 1, "start_at": None}, players=[], waiting=[],
        votes=[(SLOT, names), (SLOT + dt.timedelta(hours=1), [])], unavailable=["<@99>"],
    )  # fmt: skip
    first = e.fields[0]
    assert "18" in first.name and "<@14>" in first.value and "+3" in first.value and "<@15>" not in first.value
    assert "Pas dispo (1)" in e.fields[-1].name and "<@99>" in e.fields[-1].value
    assert all(len(f.value) <= 1024 for f in e.fields)


@pytest.mark.parametrize("uid, allowed", [(103, True), (104, False), (ORGANISER, True)])
async def test_a_voter_may_validate_their_own_slot(make, uid, allowed):
    cog, db = make(mode="vote", start_at=None, players=0)
    db.votes_by_slot = {SLOT: [103]}
    with patch.object(service, "claim_vote_win", AsyncMock(return_value=True)) as claim:
        await press(cog, "validate", uid=uid, arg=int(SLOT.timestamp()))
    assert claim.await_count == int(allowed)


# --- replacing -----------------------------------------------------------------------------------


async def _replace(cog, out, into, during=None):
    _, view = await press(cog, "replace")
    assert isinstance(view, PersonPicker)
    i = click()
    await view.on_pick(i, out)
    _, second = said(i)
    if during:
        await during()
    j = click()
    await second.on_pick(j, into)
    return second, said(j)[0]


async def test_replacing_mid_game_keeps_the_place_and_the_rank(make):
    cog, db = make(players=12)
    db.play()
    picker, _ = await _replace(cog, 3, 11)
    assert [p.id for p in picker.persons[:2]] == [10, 11]  # the waiting list first
    teams = rules.teams_of(db.played[0])
    assert Slot(11, 3) in teams.blue and teams.p_blue == 0.47
    assert [r["person_id"] for r in db.rows] == [0, 1, 2, 11, 4, 5, 6, 7, 8, 9, 10]
    assert "<@103> a remplacé <@103> par <@111>" in db.custom["last_action"]


async def test_replacing_between_games_changes_the_roster_only(make):
    cog, db = make()
    db.play("blue")
    await _replace(cog, 3, 50)
    assert db.rows[3] == {"id": 3, "person_id": 50, "user_id": None}
    assert rules.teams_of(db.played[0]) == TEAMS


async def test_a_replacement_picked_too_late_changes_nothing(make):
    cog, db = make(players=12)
    db.play()

    async def someone_else_swaps_him_out():
        await _replace(cog, 3, 10)

    _, text = await _replace(cog, 3, 11, someone_else_swaps_him_out)
    assert 11 not in rules.teams_of(db.played[0]).person_ids() and "réessaie" in text


async def test_replacing_with_lolamis_down_changes_nothing(make):
    cog, db = make(players=12)
    db.play()
    cog.client.evaluate.side_effect = LolAmisError("down")
    _, text = await _replace(cog, 3, 11)
    assert rules.teams_of(db.played[0]) == TEAMS and "ne répond pas" in text


# --- formats -------------------------------------------------------------------------------------


async def test_rematch_is_offered_only_after_a_game_with_the_same_ten(make):
    cog, db = make()
    _, first = await press(cog, "gen")
    db.play("blue")
    _, after = await press(cog, "next")
    db.rows[0] |= {"person_id": 11}
    _, changed = await press(cog, "next")
    assert ["rematch" in v.formats for v in (first, after, changed)] == [False, True, False]


async def test_rematch_swaps_sides_and_keeps_the_series(make):
    cog, db = make()
    db.play("blue")
    await choose(cog, "next", "rematch")
    assert rules.teams_of(db.played[1]).blue == TEAMS.red
    assert (db.played[1]["series"], db.played[1]["format"]) == (1, "rematch")


async def test_random_teams_do_not_come_from_the_generator(make):
    cog, db = make()
    await choose(cog, "gen", "random")
    cog.client.generate.assert_not_awaited()
    assert rules.teams_of(db.played[0]).p_blue == 0.47 and db.played[0]["format"] == "random"


async def test_regenerating_a_rematch_starts_a_new_series(make):
    cog, db = make()
    db.play("blue").play(None, rules.rematch(TEAMS), series=1, fmt="rematch")
    await choose(cog, "regen", "balanced")
    assert (db.played[1]["series"], db.played[1]["format"]) == (2, "balanced")


async def test_a_swap_between_teams_ends_the_series_but_not_a_lane_swap(make):
    cog, db = make()
    db.play("blue").play(None, rules.rematch(TEAMS), series=1, fmt="rematch")
    for a, b, series in ((5, 6, 1), (5, 0, 2)):
        _, view = await press(cog, "swap")
        await view.on_pick(click(), a, b)
        assert db.played[1]["series"] == series


async def test_two_players_launching_the_next_game_open_one(make):
    cog, db = make()
    db.play("blue")
    _, a = await press(cog, "next")
    _, b = await press(cog, "next", uid=104)
    await a.on_pick(click(), "balanced")
    i = click(104)
    await b.on_pick(i, "random")
    assert len(db.played) == 2 and "déjà" in said(i)[0]


async def test_an_unsent_result_goes_first_so_a_rematch_cannot_take_its_place(make):
    cog, db = make()
    db.play("blue").play("red", rules.rematch(TEAMS), series=1, gid=60).play(None, TEAMS, series=1)
    await press(cog, "win", arg=0)
    assert [g["lolamis_game_id"] for g in db.played] == [70, 60, 71]


# --- captains ------------------------------------------------------------------------------------


async def _captains(cog, action="gen"):
    _, view = await choose(cog, action, "captains")
    assert isinstance(view, CaptainsPicker)
    await view.on_pick(click(), 0, 5)


async def test_a_whole_draft_makes_the_game(make):
    cog, db = make()
    await _captains(cog)
    captain = {"blue": 100, "red": 105}
    while db.custom["draft"]:
        draft = json.loads(db.custom["draft"])
        _, view = await press(cog, "pick", uid=captain[rules.draft_turn(draft)])
        await view.on_pick(click(), draft["pool"][0], rules.draft_lanes(draft)[0])
    assert db.played[0]["format"] == "captains" and db.played[0]["winner"] is None
    teams = rules.teams_of(db.played[0])
    assert 0 in {s.person_id for s in teams.blue} and 5 in {s.person_id for s in teams.red}


async def test_only_the_captain_whose_turn_it_is_picks_or_the_organiser(make):
    cog, _ = make()
    await _captains(cog)
    text, view = await press(cog, "pick", uid=105)
    assert view is None and "<@100>" in text
    assert (await press(cog, "pick", uid=ORGANISER))[1] is not None


async def test_the_other_buttons_wait_for_the_draft(make):
    cog, db = make()
    await _captains(cog)
    text, view = await press(cog, "gen")
    assert view is None and "capitaines" in text
    await press(cog, "leave", uid=103)
    assert len(db.rows) == 10
    await press(cog, "undraft")
    assert db.custom["draft"] is None


async def test_lolamis_down_on_the_last_pick_keeps_the_draft(make):
    cog, db = make()
    draft = rules.new_draft(0, 5, list(range(10)), None)
    while len(draft["pool"]) > 1:
        draft = rules.draft_pick(draft, draft["pool"][0], rules.draft_lanes(draft)[0])
    db.custom["draft"] = json.dumps(draft)
    cog.client.evaluate.side_effect = LolAmisError("down")
    _, view = await press(cog, "pick", uid=100)
    i = click(100)
    await view.on_pick(i, draft["pool"][0], rules.draft_lanes(draft)[0])
    assert json.loads(db.custom["draft"]) == draft and not db.played and "ne répond pas" in said(i)[0]


# --- the card ------------------------------------------------------------------------------------


def _ids(view):
    return {c.custom_id.split(":")[1] for c in view.children}


async def test_the_card_has_the_right_buttons_in_each_state(make):
    cog, db = make()
    db.play()
    _, view, _ = await cog.render(5, draw=False)
    assert _ids(view) == {"win", "regen", "swap", "replace", "join", "end"}
    db.played[0]["winner"] = "blue"
    db.custom["last_action"] = "🏆 <@103> a donné la victoire à Bleu"
    embed, view, _ = await cog.render(5, draw=False)
    assert _ids(view) == {"next", "fix", "replace", "join", "guest", "leave", "end"}
    assert "a donné la victoire" in embed.description and "Série" not in embed.description
    await _captains(cog, "next")
    embed, view, _ = await cog.render(5)
    assert _ids(view) == {"pick", "undraft", "join", "end"}
    assert "<@100>" in embed.description


async def test_the_vote_card_has_the_not_available_button(make):
    cog, db = make(mode="vote", start_at=None, players=0)
    db.votes_by_slot = {SLOT: [103]}
    with patch.multiple(service, slots=AsyncMock(return_value=[SLOT]), unavailable=AsyncMock(return_value=[104])):
        embed, view, _ = await cog.render(5)
    assert "unavail" in _ids(view)
    assert "<@103>" in embed.fields[0].value and "<@104>" in embed.fields[-1].value


async def test_the_closed_card_names_who_won_most(make):
    cog, db = make()
    db.play("blue").play("blue").custom["status"] = "done"
    embed, _, _ = await cog.render(5)
    text = embed.fields[0].value
    assert "2 parties" in text and "<@100>" in text and "2 victoires" in text


# --- several players at once (final review) --------------------------------------------------------


def _meanwhile(cog, name, action):
    """While lol-amis computes `name`, someone else does `action`."""
    call = getattr(cog.client, name)
    answer = call.side_effect

    async def slow(*args):
        call.side_effect = answer
        await action()
        return answer(*args) if answer else call.return_value

    call.side_effect = slow


async def test_regenerating_does_not_undo_a_replacement_made_meanwhile(make):
    cog, db = make(players=12)
    db.play()
    _mean = lambda: _replace(cog, 3, 11)  # noqa: E731
    _meanwhile(cog, "generate", _mean)
    text, _ = await choose(cog, "regen", "balanced")
    assert 11 in rules.teams_of(db.played[0]).person_ids() and "réessaie" in text


async def test_a_player_leaving_while_the_teams_are_made_stops_them(make):
    cog, db = make()
    db.play("blue")
    _meanwhile(cog, "generate", lambda: press(cog, "leave", uid=103))
    text, _ = await choose(cog, "next", "balanced", uid=104)
    assert len(db.played) == 1 and "réessaie" in text


async def test_a_redo_draft_cannot_bring_back_a_replaced_player(make):
    cog, db = make(players=12)
    db.play()
    _, view = await choose(cog, "regen", "captains")
    await _replace(cog, 3, 11)
    await view.on_pick(click(), 0, 5)
    draft = json.loads(db.custom["draft"])
    assert 11 in draft["pool"] and 3 not in draft["pool"]


async def test_the_result_sent_is_the_teams_that_were_on_the_card_when_it_was_claimed(make):
    cog, db = make(players=12)
    db.play()
    new = rules.replace(TEAMS, 3, 11)
    i = click()

    async def replaced_first(**_):
        db.played[0]["teams"] = json.dumps(new.to_json())

    i.response.defer = AsyncMock(side_effect=replaced_first)
    await cog.handle(i, "win", 5, 0)
    assert cog.client.record_game.await_args.args[0] == new


async def test_undoing_a_wrong_swap_brings_the_series_back(make):
    cog, db = make()
    db.play("blue").play(None, rules.rematch(TEAMS), series=1, fmt="rematch")
    for series in (2, 1):
        _, view = await press(cog, "swap")
        await view.on_pick(click(), 5, 0)
        assert db.played[1]["series"] == series


async def test_a_guest_who_is_on_discord_keeps_their_account(make):
    cog, _ = make()
    with patch.object(service, "add_signup", AsyncMock(return_value=True)) as add:
        for pid, uid in ((11, 111), (50, None)):
            _, view = await press(cog, "guest")
            await view.on_pick(click(), pid)
            add.assert_awaited_with(5, uid, pid)

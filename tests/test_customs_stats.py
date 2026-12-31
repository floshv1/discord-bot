"""/custom classement and /custom stats: what lol-amis says, sorted, written and drawn."""

from __future__ import annotations

import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image

from bot.cogs.customs import stats, stats_picture
from bot.cogs.customs.cog import DOWN, CustomsCog
from bot.cogs.customs.lolamis import LolAmisClient, LolAmisError, Person
from bot.render.member import Look

PERSONS = {i: Person(i, n, "Or I", str(100 + i) if i < 4 else None) for i, n in enumerate("ABCDE", start=1)}


def _game(blue, red, winner):
    side = lambda ids: [{"person_id": i, "lane": k} for k, i in enumerate(ids)]  # noqa: E731
    return {"id": 1, "winner": winner, "blue": side(blue), "red": side(red)}


GAMES = [_game([1, 2], [3], "blue")] * 3 + [_game([1], [3, 4], "red")]


def _ingame(pid, note, kda, mvp=0):
    return {"person_id": pid, "name": "x", "games": 3, "wins": 1, "note": note, "kda": kda, "mvp": mvp, "ace": 0}


STATS = {
    "players": [_ingame(1, 6.0, 2.5, 1), _ingame(2, 5.0, 4.0), _ingame(4, 9.9, 9.0, 1)],
    "records": [{"key": "damage", "label": "Plus de dégâts", "value": 84895, "name": "A_b", "champion": "Neeko"}],
    "best_duos": [{"a": "A", "b": "B", "games": 3, "wins": 3}],
    "worst_duos": [{"a": "C", "b": "D", "games": 4, "wins": 0}],
    "streaks": {
        "hot": [{"person_id": 1, "name": "A", "streak": 3}],
        "cold": [{"person_id": 3, "name": "C", "streak": -2}],
    },
}
PLAYER = {
    "lanes": [
        {"lane": 0, "label": "Émeraude I", "games": 2, "wins": 2},
        {"lane": 2, "label": "Or I", "games": 3, "wins": 1},
        {"lane": 4, "label": "Or II", "games": 0, "wins": 0},
    ],
    "champions": [{"name": "Sylas", "games": 2, "wins": 2}],
    "streak": -2,
    "best_mate": {"person_id": 2, "name": "B", "games": 5, "wins": 4},
    "ingame": {"games": 4, "note": 6.6, "kda": 2.68, "mvp": 3, "ace": 9},
    "recent": [{"won": False, "note": 2.2, "champion": "Lissandra"}, {"won": True, "note": None, "champion": None}],
}


# --- numbers ----------------------------------------------------------------------------------


def test_wins_come_from_every_game_and_the_rest_from_the_imported_ones():
    rows = {r.person_id: r for r in stats.ranking(STATS, GAMES, PERSONS)}
    assert (rows[1].wins, rows[1].games, rows[1].kda) == (3, 4, 2.5)
    assert (rows[3].wins, rows[3].games, rows[3].note) == (1, 4, None)  # played, never imported
    assert 5 not in rows  # never played


def test_few_games_and_missing_numbers_go_last():
    rows = stats.ranking(STATS, GAMES, PERSONS)
    assert [r.person_id for r in stats.ordered(rows, "note")] == [1, 2, 3, 4]  # 4: best note, one game
    assert [r.person_id for r in stats.ordered(rows, "kda")][0] == 2
    assert [r.person_id for r in stats.ordered(rows, "win")][:3] == [2, 1, 3]


def test_without_any_note_the_ranking_is_by_wins():
    rows = stats.ranking({**STATS, "players": []}, GAMES, PERSONS)
    assert stats.usable_sort(rows, "note") == "win" and stats.usable_sort(rows, "win") == "win"


def test_the_asker_is_added_below_the_top():
    rows = [stats.Row(i, str(i), 3, 1, None, None, 0) for i in range(1, 15)]
    assert [n for n, _ in stats.shown(rows, 13)] == [*range(1, 11), 13]
    assert len(stats.shown(rows, 4)) == len(stats.shown(rows, None)) == 10


def test_highlights_are_written_in_french_and_names_cannot_format():
    text = "\n".join(value for _, value in stats.highlights(STATS))
    assert "3 victoires" in text and "2 défaites" in text
    assert "84 895" in text and "A\\_b" in text and "Neeko" in text
    assert stats.highlights({}) == []


# --- pictures ---------------------------------------------------------------------------------


def _size(png):
    return Image.open(io.BytesIO(png)).size


def test_the_ranking_grows_with_its_rows():
    rows = stats.shown(stats.ranking(STATS, GAMES, PERSONS), None)
    looks = {1: Look("Un nom vraiment très très long pour la colonne", title="Le Roi du Nord")}
    few = stats_picture.render_ranking(rows[:1], looks, "note", None)
    many = stats_picture.render_ranking(rows, looks, "note", 3)
    assert _size(few)[0] == _size(many)[0] and _size(many)[1] > _size(few)[1]


def test_the_player_card_draws_full_and_bare_players():
    assert _size(stats_picture.render_player(Look("A"), "Or I", stats.player(PLAYER)))
    bare = {**PLAYER, "champions": [], "best_mate": None, "ingame": None, "recent": [], "streak": 0}
    assert _size(stats_picture.render_player(Look("A"), None, stats.player(bare)))


# --- commands ---------------------------------------------------------------------------------


def _interaction(user_id=101):
    i = MagicMock()
    i.user = SimpleNamespace(id=user_id, display_name="A")
    i.response.defer = AsyncMock()
    i.response.is_done = MagicMock(return_value=True)
    i.followup.send = AsyncMock()
    i.app_permissions.attach_files = True
    return i


@pytest.fixture
def cog():
    c = CustomsCog(MagicMock())
    c.client = MagicMock()
    c.client.stats = AsyncMock(return_value=STATS)
    c.client.games = AsyncMock(return_value=GAMES)
    c.client.player_stats = AsyncMock(return_value=PLAYER)
    c.persons = AsyncMock(return_value=PERSONS)
    with patch("bot.cogs.shop.faces.member_looks", AsyncMock(return_value={})):
        yield c


async def test_ranking_command_sends_the_picture_and_the_highlights(cog):
    i = _interaction()
    await cog.show_ranking(i, "note")
    kw = i.followup.send.await_args.kwargs
    assert kw["file"].filename in kw["embed"].image.url and kw["embed"].fields


async def test_ranking_is_text_when_the_picture_fails(cog):
    i = _interaction()
    with patch.object(stats_picture, "render_ranking", side_effect=RuntimeError):
        await cog.show_ranking(i, "note")
    kw = i.followup.send.await_args.kwargs
    assert "file" not in kw and "**A**" in kw["embed"].description


async def test_player_command_for_someone_else_not_linked(cog):
    i = _interaction()
    await cog.show_player(i, SimpleNamespace(id=999, display_name="Zoé_"))
    assert "/custom lien" in i.followup.send.await_args.args[0]
    cog.client.player_stats.assert_not_awaited()


async def test_player_command_sends_the_card(cog):
    i = _interaction()
    await cog.show_player(i, i.user)
    cog.client.player_stats.assert_awaited_once_with(1)
    assert i.followup.send.await_args.kwargs["file"].filename == stats_picture.PLAYER_FILE


async def test_nobody_has_played_yet(cog):
    cog.client.games.return_value = []
    i = _interaction()
    await cog.show_ranking(i, "note")
    assert "Aucune partie" in i.followup.send.await_args.args[0]


async def test_a_member_without_a_game_gets_a_sentence(cog):
    cog.client.player_stats.return_value = {**PLAYER, "lanes": []}
    i = _interaction()
    await cog.show_player(i, i.user)
    assert "pas encore" in i.followup.send.await_args.args[0]


async def test_lolamis_down(cog):
    cog.client.stats.side_effect = LolAmisError("x")
    i = _interaction()
    await cog.show_ranking(i, "note")
    assert i.followup.send.await_args.args[0] == DOWN


async def test_client_paths():
    client = LolAmisClient("http://x", MagicMock())
    client._call = AsyncMock(return_value={})
    await client.stats()
    await client.games()
    await client.player_stats(7)
    assert [c.args[1] for c in client._call.await_args_list] == [
        "/api/stats", "/api/games", "/api/persons/7/games-stats",
    ]  # fmt: skip


async def test_a_low_rank_for_lack_of_games_is_explained(cog):
    i = _interaction(user_id=999)
    await cog.show_ranking(i, "note")  # D has the best note, in a single game
    assert "moins de 3 parties" in i.followup.send.await_args.kwargs["embed"].footer.text.lower()
    cog.client.games.return_value = GAMES[:3]
    await cog.show_ranking(i, "note")
    assert not i.followup.send.await_args.kwargs["embed"].footer.text

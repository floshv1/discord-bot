import datetime as dt
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.wrapped import service


def _rows(**overrides):
    rows = {name: [] for name in service.QUERIES}
    rows.update(overrides)
    return rows


def test_assemble_keeps_only_current_members_and_never_the_house():
    rows = _rows(
        messages=[
            {"uid": 1, "n": 120, "night": 30},
            {"uid": 2, "n": 5, "night": 0},
            {"uid": 0, "n": 9, "night": 0},
        ],
        coins=[{"uid": 0, "max_balance": 50000, "claims": 0}, {"uid": 1, "max_balance": 1800, "claims": 40}],
    )
    out = service.assemble(rows, members={1})
    assert set(out) == {1}
    assert out[1]["messages"] == 120
    assert out[1]["night_share"] == pytest.approx(0.25)
    assert out[1]["max_balance"] == 1800
    assert out[1]["claims"] == 40


def test_assemble_drops_members_without_any_activity():
    out = service.assemble(_rows(coins=[{"uid": 3, "max_balance": 1000, "claims": 0}]), members={3})
    assert out == {}


def test_assemble_music_tops_and_loldle():
    d = dt.date(2026, 11, 22)
    rows = _rows(
        tracks=[
            {"uid": 1, "title": "A", "author": "X", "n": 5},
            {"uid": 1, "title": "B", "author": "Y", "n": 2},
            {"uid": 1, "title": "C", "author": "Y", "n": 2},
        ],
        loldle=[
            {"uid": 1, "day": d, "tries": 4},
            {"uid": 1, "day": d + dt.timedelta(days=1), "tries": 2},
        ],
    )
    out = service.assemble(rows, members={1})[1]
    assert out["tracks"] == 9
    assert out["top_tracks"][0] == ["A", "X", 5]
    assert out["top_artist"] == "X"
    assert out["loldle_wins"] == 2
    assert out["loldle_best_streak"] == 2
    assert out["loldle_avg_tries"] == pytest.approx(3.0)


def test_assemble_voice_and_buddy():
    rows = _rows(
        voice=[{"uid": 1, "total": 7200.0, "longest": 5400.0}],
        buddy=[{"uid": 1, "other": 2, "seconds": 3600.0}],
    )
    out = service.assemble(rows, members={1, 2})[1]
    assert out["voice_seconds"] == 7200
    assert out["buddy_id"] == 2
    assert out["buddy_seconds"] == 3600


def test_voice_queries_cap_sessions_and_bound_them_to_the_period():
    for name in ("voice", "buddy"):
        sql = service.QUERIES[name]
        assert "INTERVAL '12 hours'" in sql
        assert "LEAST(" in sql and "GREATEST(" in sql


def test_summary_totals_and_podiums():
    stats = {
        1: {"messages": 100, "voice_seconds": 3600, "loldle_wins": 3},
        2: {"messages": 300, "voice_seconds": 0},
    }
    rows = _rows(
        server_track=[{"title": "A", "author": "X", "n": 9}],
        busiest_day=[{"day": dt.date(2026, 6, 1), "n": 400}],
        server_channel=[{"channel_id": 55, "n": 900}],
    )
    summary = service.summarise(rows, stats)
    assert summary["totals"]["messages"] == 400
    assert summary["podiums"]["messages"] == [[2, 300], [1, 100]]
    assert summary["podiums"]["voice_seconds"] == [[1, 3600]]
    assert summary["top_track"] == ["A", "X", 9]
    assert summary["busiest_day"] == "2026-06-01"
    assert summary["top_channel_id"] == 55


@pytest.mark.asyncio
async def test_save_snapshot_replaces_the_year_in_one_transaction():
    conn = MagicMock()
    conn.execute = AsyncMock()
    conn.executemany = AsyncMock()
    tx = MagicMock()
    tx.__aenter__ = AsyncMock()
    tx.__aexit__ = AsyncMock(return_value=False)
    conn.transaction = MagicMock(return_value=tx)
    acquire = MagicMock()
    acquire.__aenter__ = AsyncMock(return_value=conn)
    acquire.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=acquire)

    end = dt.datetime(2026, 12, 4, 19, tzinfo=dt.UTC)
    with patch("bot.cogs.wrapped.service.get_pool", return_value=pool):
        await service.save_snapshot(1, 2026, end, {7: {"messages": 3}}, {"totals": {}})

    conn.transaction.assert_called_once()
    first_sql = conn.execute.await_args_list[0].args[0]
    assert "DELETE FROM wrapped_stats" in first_sql
    conn.executemany.assert_awaited_once()
    assert any("wrapped_runs" in c.args[0] for c in conn.execute.await_args_list)


def test_buddy_falls_back_to_the_best_partner_still_on_the_server():
    rows = _rows(
        voice=[{"uid": 1, "total": 9000.0, "longest": 9000.0}],
        buddy=[{"uid": 1, "other": 3, "seconds": 9000.0}, {"uid": 1, "other": 2, "seconds": 3600.0}],
    )
    out = service.assemble(rows, members={1, 2})[1]
    assert out["buddy_id"] == 2
    assert out["buddy_seconds"] == 3600


def test_buddy_query_returns_every_pair_and_python_keeps_the_longest():
    # A DISTINCT ON in SQL would keep a partner who left the server and drop the next one.
    assert "DISTINCT ON" not in service.QUERIES["buddy"]
    rows = _rows(buddy=[{"uid": 1, "other": 2, "seconds": 3600.0}, {"uid": 1, "other": 4, "seconds": 7200.0}])
    out = service.assemble({**rows, "voice": [{"uid": 1, "total": 9000.0, "longest": 9000.0}]}, members={1, 2, 4})
    assert out[1]["buddy_id"] == 4


def test_assemble_monthly_series_are_twelve_slots_for_members_only():
    rows = _rows(
        messages=[{"uid": 1, "n": 7, "night": 0}],
        messages_monthly=[
            {"uid": 1, "month": 5, "n": 4},
            {"uid": 1, "month": 12, "n": 3},
            {"uid": 9, "month": 6, "n": 50},
        ],
        voice_monthly=[{"uid": 1, "month": 6, "total": 3600.4}],
    )
    out = service.assemble(rows, members={1})
    assert set(out) == {1}
    assert out[1]["monthly_messages"] == [0, 0, 0, 0, 4, 0, 0, 0, 0, 0, 0, 3]
    assert out[1]["monthly_voice"] == [0, 0, 0, 0, 0, 3600, 0, 0, 0, 0, 0, 0]


def test_summary_has_the_server_months_and_a_top_ten_without_the_rest():
    stats = {
        uid: {"messages": uid * 10, "voice_seconds": uid * 3600, "monthly_messages": [0] * 11 + [uid]}
        for uid in range(1, 13)
    }
    stats[13] = {"messages": 5}  # no voice, no monthly series
    summary = service.summarise(_rows(), stats)
    assert [uid for uid, _ in summary["top_people"]["messages"]] == list(range(12, 2, -1))
    assert len(summary["top_people"]["voice_seconds"]) == 10
    assert 13 not in [uid for uid, _ in summary["top_people"]["voice_seconds"]]
    assert summary["monthly_messages"][11] == sum(range(1, 13))
    assert summary["monthly_voice"] == [0] * 12
